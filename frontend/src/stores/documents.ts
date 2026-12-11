import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { dashboardApi } from '@/api/dashboard'
import { ApiError } from '@/api/client'
import { documentsApi } from '@/api/documents'
import { useAuthStore } from '@/stores/auth'
import type {
  ContentReviewMode,
  DashboardSummary,
  DocumentRead,
  DocumentStatus,
  DocumentType,
  DocumentUpdate,
} from '@/types/document'

export interface UploadManyResult {
  uploaded: DocumentRead[]
  failed: { name: string; error: unknown }[]
}

const MAX_RETRY_WAIT_SECONDS = 60

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export interface PendingAction {
  action: string
  documentId: number | null
}

export const useDocumentsStore = defineStore('documents', () => {
  const documents = ref<DocumentRead[]>([])
  const summary = ref<DashboardSummary | null>(null)
  const selectedId = ref<number | null>(null)
  const search = ref('')
  const statusFilter = ref<'all' | DocumentStatus>('all')
  const typeFilter = ref<'all' | DocumentType>('all')
  const tagFilter = ref('')
  /** Documents whose extracted text contains the search query: id -> snippet. */
  const contentHits = ref<Record<number, string>>({})
  const contentQuery = ref('')
  const uploadProgress = ref<{ done: number; total: number } | null>(null)
  const loading = ref(false)
  const loadFailed = ref(false)
  const pendingAction = ref<PendingAction | null>(null)
  let loadSequence = 0

  const selectedDocument = computed(
    () => documents.value.find((document) => document.id === selectedId.value) ?? null,
  )
  const processedDocuments = computed(() =>
    documents.value.filter((document) => document.status === 'processed'),
  )
  const allTags = computed(() => {
    const tags = new Map<string, string>()
    for (const document of documents.value) {
      for (const tag of document.tags ?? []) {
        if (!tags.has(tag.toLocaleLowerCase())) tags.set(tag.toLocaleLowerCase(), tag)
      }
    }
    return [...tags.values()].sort((a, b) => a.localeCompare(b))
  })
  const filteredDocuments = computed(() => {
    const query = search.value.trim().toLocaleLowerCase()
    const hits = contentQuery.value === query ? contentHits.value : {}
    const tag = tagFilter.value.toLocaleLowerCase()
    return documents.value.filter((document) => {
      const matchesStatus =
        statusFilter.value === 'all' || document.status === statusFilter.value
      const matchesType = typeFilter.value === 'all' || (document.doc_type ?? 'unknown') === typeFilter.value
      const matchesTag = !tag || (document.tags ?? []).some((value) => value.toLocaleLowerCase() === tag)
      const matchesSearch =
        !query ||
        document.id in hits ||
        [
          ...(document.tags ?? []),
          document.filename,
          document.content_type,
          document.detected_language,
          document.status,
          document.ai_summary,
          document.content_review,
          document.layout_review,
        ].some((value) => String(value ?? '').toLocaleLowerCase().includes(query))
      return matchesStatus && matchesType && matchesTag && matchesSearch
    })
  })
  const filtersActive = computed(
    () => !!search.value.trim() || statusFilter.value !== 'all' || typeFilter.value !== 'all' || !!tagFilter.value,
  )
  const busy = computed(() => loading.value || pendingAction.value !== null)

  function isPending(action: string, documentId: number | null = null): boolean {
    return (
      pendingAction.value?.action === action &&
      (documentId === null || pendingAction.value.documentId === documentId)
    )
  }

  async function load(refreshSession = true): Promise<void> {
    const requestId = ++loadSequence
    loading.value = true
    loadFailed.value = false
    try {
      if (refreshSession) {
        await useAuthStore().checkSession()
      }
      const [nextSummary, nextDocuments] = await Promise.all([
        dashboardApi.summary(),
        documentsApi.list(),
      ])
      if (requestId !== loadSequence) return
      summary.value = nextSummary
      documents.value = nextDocuments
      if (
        selectedId.value !== null &&
        !documents.value.some((document) => document.id === selectedId.value)
      ) {
        selectedId.value = null
      }
    } catch (error) {
      if (requestId !== loadSequence) return
      loadFailed.value = true
      throw error
    } finally {
      if (requestId === loadSequence) loading.value = false
    }
  }

  async function runDocumentAction(
    action: string,
    documentId: number,
    request: () => Promise<DocumentRead>,
  ): Promise<DocumentRead> {
    pendingAction.value = { action, documentId }
    try {
      const updated = await request()
      selectedId.value = updated.id
      await load()
      return updated
    } finally {
      pendingAction.value = null
    }
  }

  async function upload(file: File): Promise<DocumentRead> {
    pendingAction.value = { action: 'upload', documentId: null }
    try {
      const created = await documentsApi.upload(file)
      selectedId.value = created.id
      await load()
      return created
    } finally {
      pendingAction.value = null
    }
  }

  async function uploadOne(file: File): Promise<DocumentRead> {
    try {
      return await documentsApi.upload(file)
    } catch (error) {
      // A large batch can hit the per-minute upload limit: wait as the server says, once.
      if (error instanceof ApiError && error.status === 429) {
        const seconds = Math.min(Number(error.retryAfter) || 5, MAX_RETRY_WAIT_SECONDS)
        await wait(seconds * 1000)
        return documentsApi.upload(file)
      }
      throw error
    }
  }

  /** Upload files one by one; one failure does not stop the others. */
  async function uploadMany(files: File[]): Promise<UploadManyResult> {
    const result: UploadManyResult = { uploaded: [], failed: [] }
    pendingAction.value = { action: 'upload', documentId: null }
    uploadProgress.value = { done: 0, total: files.length }
    try {
      for (const file of files) {
        try {
          result.uploaded.push(await uploadOne(file))
        } catch (error) {
          result.failed.push({ name: file.name, error })
        }
        uploadProgress.value = { done: uploadProgress.value.done + 1, total: files.length }
      }
      const last = result.uploaded[result.uploaded.length - 1]
      if (last) selectedId.value = last.id
      await load()
      return result
    } finally {
      pendingAction.value = null
      uploadProgress.value = null
    }
  }

  function update(documentId: number, payload: DocumentUpdate): Promise<DocumentRead> {
    return runDocumentAction('update', documentId, () => documentsApi.update(documentId, payload))
  }

  /** Search inside document text; results merge into filteredDocuments for the same query. */
  async function searchContent(query: string, signal?: AbortSignal): Promise<void> {
    const normalized = query.trim().toLocaleLowerCase()
    if (normalized.length < 2) {
      contentHits.value = {}
      contentQuery.value = ''
      return
    }
    const hits = await documentsApi.search(normalized, signal)
    if (search.value.trim().toLocaleLowerCase() !== normalized) return
    contentHits.value = Object.fromEntries(hits.map((hit) => [hit.document_id, hit.snippet]))
    contentQuery.value = normalized
  }

  function clearFilters(): void {
    search.value = ''
    statusFilter.value = 'all'
    typeFilter.value = 'all'
    tagFilter.value = ''
  }

  function analyze(documentId: number): Promise<DocumentRead> {
    return runDocumentAction('analyze', documentId, () => documentsApi.analyze(documentId))
  }

  function summarize(documentId: number, consent = false): Promise<DocumentRead> {
    return runDocumentAction('summarize', documentId, () =>
      documentsApi.summarize(documentId, consent),
    )
  }

  function reviewContent(
    documentId: number,
    mode: ContentReviewMode,
    consent = false,
  ): Promise<DocumentRead> {
    return runDocumentAction('content-review', documentId, () =>
      documentsApi.reviewContent(documentId, mode, consent),
    )
  }

  function reviewLayout(documentId: number): Promise<DocumentRead> {
    return runDocumentAction('layout-review', documentId, () =>
      documentsApi.reviewLayout(documentId),
    )
  }

  async function remove(documentId: number): Promise<void> {
    pendingAction.value = { action: 'delete', documentId }
    try {
      await documentsApi.remove(documentId)
      if (selectedId.value === documentId) {
        selectedId.value = null
      }
      await load()
    } finally {
      pendingAction.value = null
    }
  }

  function clear(): void {
    loadSequence += 1
    documents.value = []
    summary.value = null
    selectedId.value = null
    search.value = ''
    statusFilter.value = 'all'
    typeFilter.value = 'all'
    tagFilter.value = ''
    contentHits.value = {}
    contentQuery.value = ''
    uploadProgress.value = null
    loading.value = false
    loadFailed.value = false
    pendingAction.value = null
  }

  return {
    documents,
    summary,
    selectedId,
    search,
    statusFilter,
    typeFilter,
    tagFilter,
    contentHits,
    contentQuery,
    uploadProgress,
    allTags,
    filtersActive,
    loading,
    loadFailed,
    pendingAction,
    selectedDocument,
    processedDocuments,
    filteredDocuments,
    busy,
    isPending,
    load,
    upload,
    uploadMany,
    update,
    searchContent,
    clearFilters,
    analyze,
    summarize,
    reviewContent,
    reviewLayout,
    remove,
    clear,
  }
})
