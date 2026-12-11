<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import DocumentTableRow from './DocumentTableRow.vue'
import DocumentUpload from './DocumentUpload.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useToasts } from '@/composables/useToasts'
import { useExternalTextConsent } from '@/composables/useExternalTextConsent'
import { useDocumentsStore } from '@/stores/documents'
import { DOCUMENT_TYPES } from '@/types/document'

const { t } = useI18n()
const documentsStore = useDocumentsStore()
const { handle } = useApiErrorHandler()
const { show } = useToasts()
const requestConsent = useExternalTextConsent()
const uploadOpen = ref(false)
const uploadTrigger = ref<HTMLButtonElement | null>(null)
const searchingText = ref(false)
let searchTimer: ReturnType<typeof setTimeout> | undefined
let searchAbort: AbortController | null = null

// Search inside document text after the user stops typing; filename search stays instant.
watch(
  () => documentsStore.search,
  (value) => {
    clearTimeout(searchTimer)
    searchAbort?.abort()
    if (value.trim().length < 2) {
      searchingText.value = false
      void documentsStore.searchContent('')
      return
    }
    searchTimer = setTimeout(async () => {
      searchAbort = new AbortController()
      searchingText.value = true
      try {
        await documentsStore.searchContent(value, searchAbort.signal)
      } catch (error) {
        if (!(error instanceof DOMException && error.name === 'AbortError')) handle(error)
      } finally {
        searchingText.value = false
      }
    }, 350)
  },
)

onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  searchAbort?.abort()
})

async function closeUpload(): Promise<void> {
  uploadOpen.value = false
  await nextTick()
  uploadTrigger.value?.focus()
}

async function reload(): Promise<void> {
  try {
    await documentsStore.load()
  } catch (error) {
    handle(error)
  }
}

async function analyze(documentId: number): Promise<void> {
  try {
    await documentsStore.analyze(documentId)
    show(t('analysis.queued'), 'success')
  } catch (error) {
    handle(error)
  }
}

async function summarize(documentId: number): Promise<void> {
  try {
    const consent = await requestConsent()
    if (consent === null) return
    await documentsStore.summarize(documentId, consent)
    show(t('summary.generated'), 'success')
  } catch (error) {
    handle(error)
  }
}

async function remove(documentId: number): Promise<void> {
  if (!window.confirm(t('delete.confirm'))) {
    return
  }
  try {
    await documentsStore.remove(documentId)
    show(t('delete.completed'), 'success')
  } catch (error) {
    handle(error)
  }
}
</script>

<template>
  <article class="panel document-library" :aria-label="t('documents.title')" :aria-busy="documentsStore.loading">
    <div class="panel-head">
      <h2 class="panel-title">{{ t('documents.title') }}</h2>
      <span class="muted" role="status">
        {{
          documentsStore.loading
            ? t('common.loading')
            : t('documents.shown', { count: documentsStore.filteredDocuments.length })
        }}
      </span>
    </div>
    <div class="panel-body">
      <div class="library-toolbar">
        <input
          v-model="documentsStore.search"
          class="field"
          :placeholder="t('documents.search_placeholder')"
          :aria-label="t('documents.search_label')"
        />
        <select
          v-model="documentsStore.typeFilter"
          class="select"
          data-testid="type-filter"
          :aria-label="t('documents.type_filter_label')"
        >
          <option value="all">{{ t('doc_type.all') }}</option>
          <option v-for="type in DOCUMENT_TYPES" :key="type" :value="type">{{ t(`doc_type.${type}`) }}</option>
        </select>
        <select
          v-if="documentsStore.allTags.length || documentsStore.tagFilter"
          v-model="documentsStore.tagFilter"
          class="select"
          data-testid="tag-filter"
          :aria-label="t('documents.tag_filter_label')"
        >
          <option value="">{{ t('documents.all_tags') }}</option>
          <option v-for="tag in documentsStore.allTags" :key="tag" :value="tag">#{{ tag }}</option>
        </select>
        <select
          v-model="documentsStore.statusFilter"
          class="select"
          :aria-label="t('documents.status_filter_label')"
        >
          <option value="all">{{ t('status.all') }}</option>
          <option value="uploaded">{{ t('status.uploaded') }}</option>
          <option value="analyzing">{{ t('status.analyzing') }}</option>
          <option value="processed">{{ t('status.processed') }}</option>
          <option value="failed">{{ t('status.failed') }}</option>
        </select>
        <button
          ref="uploadTrigger"
          class="button primary"
          type="button"
          :aria-expanded="uploadOpen"
          aria-controls="document-upload"
          @click="uploadOpen = !uploadOpen"
        >
          <span aria-hidden="true">＋</span> {{ t('upload.title') }}
        </button>
      </div>
      <p v-if="searchingText" class="muted search-note" role="status">{{ t('documents.searching_text') }}</p>
      <DocumentUpload v-if="uploadOpen" id="document-upload" @close="closeUpload" />
      <div v-if="documentsStore.loadFailed" class="library-error" role="alert">
        <span>{{ t('documents.load_failed') }}</span>
        <button class="button small" type="button" :disabled="documentsStore.loading" @click="reload">{{ t('actions.refresh') }}</button>
      </div>
      <div class="table-wrap" role="region" :aria-label="t('documents.title')" tabindex="0">
        <table class="documents-table">
          <colgroup><col class="file-column" /><col class="status-column" /><col class="size-column" /><col class="date-column" /><col class="action-column" /></colgroup>
          <thead>
            <tr>
              <th scope="col">{{ t('documents.file') }}</th>
              <th scope="col">{{ t('documents.status') }}</th>
              <th scope="col">{{ t('documents.size') }}</th>
              <th scope="col">{{ t('documents.added') }}</th>
              <th scope="col">{{ t('documents.actions') }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-if="documentsStore.loading && !documentsStore.documents.length">
              <tr v-for="index in 4" :key="index">
                <td colspan="5">
                  <div class="skeleton" style="height: 28px; border-radius: 6px"></div>
                </td>
              </tr>
            </template>
            <tr v-else-if="!documentsStore.filteredDocuments.length && !documentsStore.loadFailed">
              <td colspan="5" class="library-empty">
                <template v-if="documentsStore.documents.length">
                  <p>{{ t('documents.empty') }}</p>
                  <button class="button small" type="button" @click="documentsStore.clearFilters()">{{ t('documents.clear_filters') }}</button>
                </template>
                <EmptyState
                  v-else
                  :title="t('documents.empty_title')"
                  :text="t('empty.documents_text')"
                  :steps="[t('empty.documents_step1'), t('empty.documents_step2'), t('empty.documents_step3')]"
                >
                  <button class="button primary" type="button" data-testid="empty-upload" @click="uploadOpen = true">{{ t('empty.documents_action') }}</button>
                </EmptyState>
              </td>
            </tr>
            <DocumentTableRow
              v-for="document in documentsStore.filteredDocuments"
              v-else
              :key="document.id"
              :document="document"
              @analyze="analyze"
              @summarize="summarize"
              @remove="remove"
            />
          </tbody>
        </table>
      </div>
    </div>
  </article>
</template>

<style scoped>
.document-library .panel-head { background: transparent; border: 0; padding-bottom: 0; }
.document-library .panel-title { font-size: 22px; }
.library-toolbar { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }
.library-toolbar .field { flex: 1 1 220px; min-width: 0; }
.library-toolbar .select { flex: 0 1 170px; width: auto; min-width: 130px; }
.library-toolbar .button { flex: 0 0 auto; }
.search-note { margin: -8px 0 12px; font-size: 13px; }
.documents-table { table-layout: fixed; min-width: 920px; }
.file-column { width: auto; }
.status-column { width: 140px; }
.size-column { width: 85px; }
.date-column { width: 125px; }
.action-column { width: 200px; }
.library-empty { text-align: center; height: 200px; color: var(--text-soft); }
.library-empty strong { color: var(--text); font-size: 18px; }
.library-empty p { margin: 10px 0; }
.library-error { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; color: var(--danger); margin-bottom: 16px; }
@media (max-width: 600px) {
  .library-toolbar .field { flex-basis: 100%; }
  .library-toolbar .select { flex: 1 1 130px; }
}
</style>
