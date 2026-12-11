<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ShowInDocument from '@/components/documents/ShowInDocument.vue'
import AnswerFeedback from '@/components/common/AnswerFeedback.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { answerText, citedDocumentIds } from '@/utils/answerText'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { casesApi } from '@/api/cases'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useDocumentsStore } from '@/stores/documents'
import type {
  AIChatMessageLike,
  CaseDeadline,
  CaseDetail,
  CaseFact,
  CaseFactKey,
  CaseFactWrite,
  CaseReview,
  CaseSummary,
  LibraryAskResponse,
} from '@/types/document'
import StatusBadge from '@/components/common/StatusBadge.vue'
import { deadlineStatusTone } from '@/utils/status'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const store = useDocumentsStore()
const { handle } = useApiErrorHandler()

const cases = ref<CaseSummary[]>([])
const deadlines = ref<CaseDeadline[]>([])
const detail = ref<CaseDetail | null>(null)
const caseReview = ref<CaseReview | null>(null)
const newName = ref('')
const selectedDocument = ref<number | null>(null)
const queueing = ref(false)
const renaming = ref(false)
const renameValue = ref('')
const factKeys: CaseFactKey[] = [
  'contract_date',
  'due_date',
  'delivery_date',
  'total_amount',
  'payment_term_days',
  'penalty_rate_percent_per_day',
]
const factForm = ref<CaseFactWrite | null>(null)
const editingFactId = ref<number | null>(null)
let pollTimer: ReturnType<typeof setTimeout> | null = null
const question = ref('')
const pseudonymize = ref(false)
const asking = ref(false)
const answer = ref<LibraryAskResponse | null>(null)
const chatHistory = ref<AIChatMessageLike[]>([])
const askedQuestion = ref('')
const reportFormat = ref<'html' | 'md' | 'docx'>('html')

const caseId = computed(() => (route.params.id ? Number(route.params.id) : null))
const available = computed(() => {
  const inCase = new Set(detail.value?.documents.map((doc) => doc.document_id))
  return store.documents.filter((doc) => doc.status === 'processed' && !inCase.has(doc.id))
})
const extracting = computed(() =>
  (detail.value?.documents ?? []).some((doc) => doc.extract_status === 'pending' || doc.extract_status === 'running'),
)
const busy = computed(() => queueing.value || extracting.value)

async function guarded<T>(action: () => Promise<T>): Promise<T | null> {
  try {
    return await action()
  } catch (error) {
    handle(error)
    return null
  }
}

async function load(): Promise<void> {
  answer.value = null
  chatHistory.value = []
  caseReview.value = null
  if (caseId.value === null) {
    detail.value = null
    const [loadedCases, loadedDeadlines] = await Promise.all([
      guarded(() => casesApi.list()),
      guarded(() => casesApi.deadlines()),
    ])
    cases.value = loadedCases ?? []
    deadlines.value = loadedDeadlines ?? []
    return
  }
  const [loadedDetail, loadedReview] = await Promise.all([
    guarded(() => casesApi.get(caseId.value as number)),
    guarded(() => casesApi.review(caseId.value as number)),
  ])
  detail.value = loadedDetail
  caseReview.value = loadedReview
  schedulePoll()
}

function stopPoll(): void {
  if (pollTimer !== null) clearTimeout(pollTimer)
  pollTimer = null
}

// Extraction runs in the background worker; refresh the case until every document is finished.
function schedulePoll(): void {
  stopPoll()
  if (!extracting.value || caseId.value === null) return
  const id = caseId.value
  pollTimer = setTimeout(async () => {
    const updated = await guarded(() => casesApi.get(id))
    if (updated && caseId.value === id) {
      detail.value = updated
      schedulePoll()
    }
  }, 2000)
}

async function create(): Promise<void> {
  if (!newName.value.trim()) return
  const created = await guarded(() => casesApi.create(newName.value.trim()))
  if (created) {
    newName.value = ''
    await router.push(`/cases/${created.id}`)
  }
}

async function removeCase(): Promise<void> {
  if (caseId.value === null) return
  await guarded(() => casesApi.remove(caseId.value as number))
  await router.push('/cases')
}

async function addDocument(): Promise<void> {
  if (caseId.value === null || selectedDocument.value === null) return
  const updated = await guarded(() => casesApi.addDocument(caseId.value as number, selectedDocument.value as number))
  if (updated) {
    detail.value = updated
    caseReview.value = await guarded(() => casesApi.review(caseId.value as number))
  }
  selectedDocument.value = null
}

const caseFileInput = ref<HTMLInputElement | null>(null)
const uploadingToCase = ref(false)

/** Upload new files and put them straight into this case. */
async function uploadToCase(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? []).filter((file) => /\.(pdf|docx)$/i.test(file.name))
  input.value = ''
  if (caseId.value === null || !files.length) return
  const id = caseId.value
  uploadingToCase.value = true
  try {
    const result = await store.uploadMany(files)
    for (const failure of result.failed) handle(failure.error)
    let updated: CaseDetail | null | undefined = null
    for (const document of result.uploaded) {
      updated = (await guarded(() => casesApi.addDocument(id, document.id))) ?? updated
    }
    if (updated && caseId.value === id) {
      detail.value = updated
      caseReview.value = await guarded(() => casesApi.review(id))
    }
  } finally {
    uploadingToCase.value = false
  }
}

async function removeDocument(documentId: number): Promise<void> {
  if (caseId.value === null) return
  const updated = await guarded(() => casesApi.removeDocument(caseId.value as number, documentId))
  if (updated) {
    detail.value = updated
    caseReview.value = await guarded(() => casesApi.review(caseId.value as number))
  }
}

async function analyze(): Promise<void> {
  if (caseId.value === null || !detail.value) return
  queueing.value = true
  const documents = detail.value.documents.filter((doc) => doc.status === 'processed')
  for (const doc of documents) {
    const updated = await guarded(() => casesApi.extract(caseId.value as number, doc.document_id))
    if (!updated) break
    detail.value = updated
  }
  queueing.value = false
  schedulePoll()
}

function startRename(): void {
  renameValue.value = detail.value?.name ?? ''
  renaming.value = true
}

async function saveRename(): Promise<void> {
  if (caseId.value === null || !renameValue.value.trim()) return
  const updated = await guarded(() => casesApi.rename(caseId.value as number, renameValue.value.trim()))
  if (updated) detail.value = updated
  renaming.value = false
}

function newFact(): void {
  editingFactId.value = null
  factForm.value = {
    document_id: detail.value?.documents[0]?.document_id ?? 0,
    key: 'due_date',
    value: '',
    unit: '',
    page: null,
    note: '',
  }
}

function editFact(fact: CaseFact): void {
  editingFactId.value = fact.id
  factForm.value = {
    document_id: fact.document_id,
    key: fact.key as CaseFactKey,
    value: fact.value,
    unit: fact.unit,
    page: fact.page,
    note: fact.manual ? fact.quote : '',
  }
}

async function saveFact(): Promise<void> {
  if (caseId.value === null || !factForm.value) return
  const id = caseId.value
  const form = { ...factForm.value, page: factForm.value.page || null }
  const factId = editingFactId.value
  const updated = await guarded(() =>
    factId === null ? casesApi.addFact(id, form) : casesApi.updateFact(id, factId, form),
  )
  if (updated) {
    detail.value = updated
    factForm.value = null
    editingFactId.value = null
  }
}

async function deleteFact(factId: number): Promise<void> {
  if (caseId.value === null) return
  const updated = await guarded(() => casesApi.deleteFact(caseId.value as number, factId))
  if (updated) detail.value = updated
}

async function ask(): Promise<void> {
  if (caseId.value === null || !question.value.trim()) return
  const trimmed = question.value.trim()
  asking.value = true
  const res = await guarded(() =>
    casesApi.ask(caseId.value as number, trimmed, pseudonymize.value, chatHistory.value.slice(-10)),
  )
  answer.value = res
  if (res) {
    askedQuestion.value = trimmed
    const reply = res.answer || res.conclusions?.map((c) => c.observation).join(' ') || ''
    chatHistory.value = [
      ...chatHistory.value,
      { role: 'user' as const, content: trimmed },
      { role: 'assistant' as const, content: reply },
    ].slice(-10)
  }
  asking.value = false
}

onMounted(() => {
  if (!store.documents.length) void store.load()
  void load()
})
watch(caseId, () => void load())
onBeforeUnmount(stopPoll)
</script>

<template>
  <main class="cases-page page-stack">
    <!-- List of cases -->
    <section v-if="caseId === null" class="panel">
      <div class="panel-body">
        <h2>{{ t('cases.title') }}</h2>
        <p class="section-help">{{ t('cases.intro') }}</p>
        <form class="inline-form" @submit.prevent="create">
          <label class="visually-hidden" for="case-name">{{ t('cases.new_name') }}</label>
          <input id="case-name" v-model="newName" maxlength="120" :placeholder="t('cases.new_name')" />
          <button class="button primary" type="submit" :disabled="!newName.trim()">{{ t('cases.create') }}</button>
        </form>
        <EmptyState
          v-if="!cases.length"
          :title="t('empty.cases_title')"
          :steps="[t('empty.cases_step1'), t('empty.cases_step2'), t('empty.cases_step3')]"
        />
        <ul v-if="cases.length" class="case-cards">
          <li v-for="item in cases" :key="item.id">
            <RouterLink class="case-card" :to="`/cases/${item.id}`">
              <span class="case-card-name">{{ item.name }}</span>
              <span class="case-card-meta">{{ t('cases.documents_count', { count: item.documents_count }) }}</span>
              <span class="case-card-arrow" aria-hidden="true">→</span>
            </RouterLink>
          </li>
        </ul>

        <h3>{{ t('cases.deadlines_title') }}</h3>
        <p v-if="!deadlines.length" class="control-help">{{ t('cases.deadlines_empty') }}</p>
        <a v-if="deadlines.length" class="button" :href="casesApi.deadlinesIcsUrl()" download>{{ t('cases.download_ics') }}</a>
        <ul v-if="deadlines.length" class="case-list">
          <li v-for="(d, idx) in deadlines" :key="`${d.case_id}-${d.document_id}-${idx}`">
            <StatusBadge :class="['deadline-badge', d.status]" :tone="deadlineStatusTone(d.status)">{{ t(`cases.deadline_status.${d.status}`) }}</StatusBadge>
            <b>{{ d.date }}</b> · {{ d.label }} —
            <RouterLink :to="`/cases/${d.case_id}`">{{ d.case_name }}</RouterLink>
            ({{ d.document_name }})
            <blockquote>«{{ d.quote }}» <ShowInDocument :document-id="d.document_id" :page="d.page" :quote="d.quote" :name="d.document_name" /></blockquote>
          </li>
        </ul>
      </div>
    </section>

    <!-- One case -->
    <template v-else-if="detail">
      <section class="panel">
        <div class="panel-body">
          <RouterLink class="back-link" to="/cases">← {{ t('cases.back') }}</RouterLink>
          <form v-if="renaming" class="inline-form" @submit.prevent="saveRename">
            <label class="visually-hidden" for="case-rename">{{ t('cases.rename') }}</label>
            <input id="case-rename" v-model="renameValue" maxlength="120" />
            <button class="button primary" type="submit" :disabled="!renameValue.trim()">{{ t('cases.save') }}</button>
            <button class="button" type="button" @click="renaming = false">{{ t('common.cancel') }}</button>
          </form>
          <div v-else class="inline-form case-title">
            <h2>{{ detail.name }}</h2>
            <button class="button" type="button" data-testid="rename-case" @click="startRename">{{ t('cases.rename') }}</button>
          </div>

          <h3>{{ t('cases.documents') }}</h3>
          <p v-if="!detail.documents.length" class="empty-note">{{ t('cases.no_documents') }}</p>
          <ul v-if="detail.documents.length" class="case-list doc-list">
            <li v-for="doc in detail.documents" :key="doc.document_id">
              <span class="doc-name">{{ doc.filename }}</span>
              <span v-if="doc.extract_status === 'pending' || doc.extract_status === 'running'" class="control-help" role="status">
                {{ t(`cases.extract_status.${doc.extract_status}`, { progress: doc.extract_progress ?? 0 }) }}
              </span>
              <span v-else-if="doc.extract_status === 'failed'" class="extract-error" role="alert">
                {{ t('cases.extract_status.failed', { error: doc.extract_error ?? '' }) }}
              </span>
              <span v-else-if="doc.facts_extracted" class="control-help">✓ {{ t('cases.extracted') }}</span>
              <button class="button" type="button" :disabled="busy" @click="removeDocument(doc.document_id)">{{ t('cases.remove') }}</button>
            </li>
          </ul>
          <div class="inline-form">
            <label class="visually-hidden" for="case-add">{{ t('cases.add_document') }}</label>
            <select id="case-add" v-model="selectedDocument">
              <option :value="null" disabled>{{ t('cases.add_document') }}</option>
              <option v-for="doc in available" :key="doc.id" :value="doc.id">{{ doc.filename }}</option>
            </select>
            <button class="button" type="button" :disabled="selectedDocument === null" @click="addDocument">{{ t('cases.add') }}</button>
            <input
              ref="caseFileInput"
              class="visually-hidden"
              type="file"
              multiple
              accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              tabindex="-1"
              data-testid="case-upload-input"
              @change="uploadToCase"
            />
            <button class="button" type="button" :disabled="uploadingToCase || store.busy" data-testid="case-upload" @click="caseFileInput?.click()">
              {{ uploadingToCase && store.uploadProgress ? t('upload.uploading_many', store.uploadProgress) : t('cases.upload_files') }}
            </button>
          </div>
          <div class="inline-form case-actions">
            <button class="button primary" type="button" :disabled="busy || !detail.documents.length" @click="analyze">
              {{ busy ? t('cases.analyzing') : t('cases.analyze') }}
            </button>
            <span class="spacer" aria-hidden="true"></span>
            <select v-model="reportFormat" class="report-format" aria-label="Report format">
              <option value="html">HTML</option>
              <option value="docx">Word (DOCX)</option>
              <option value="md">Markdown</option>
            </select>
            <a class="button" :href="casesApi.reportUrl(detail.id, reportFormat)" download>
              {{ t('cases.download_report') }}
            </a>
          </div>
          <p class="control-help">{{ t('cases.analyze_hint') }}</p>
        </div>
      </section>

      <section class="panel">
        <div class="panel-body" aria-live="polite">
          <h3>{{ t('cases.review_title') }}</h3>
          <p v-if="caseReview && !caseReview.findings.length" class="control-help">{{ t('cases.review_none') }}</p>
          <article
            v-for="(item, index) in caseReview?.findings ?? []"
            :key="`${item.code}-${index}`"
            class="contradiction"
          >
            <strong>{{ t(`contract_check.severity.${item.severity}`) }}: {{ t(`cases.review_code.${item.code}`, item.params) }}</strong>
            <ul>
              <li>
                <b>{{ item.primary_document_name }}</b><template v-if="item.primary_page">, {{ t('cases.page', { page: item.primary_page }) }}</template>
                <blockquote>«{{ item.primary_quote }}» <ShowInDocument :document-id="item.primary_document_id" :page="item.primary_page" :quote="item.primary_quote" :name="item.primary_document_name" /></blockquote>
              </li>
              <li>
                <b>{{ item.secondary_document_name }}</b><template v-if="item.secondary_page">, {{ t('cases.page', { page: item.secondary_page }) }}</template>
                <blockquote>«{{ item.secondary_quote }}» <ShowInDocument :document-id="item.secondary_document_id" :page="item.secondary_page" :quote="item.secondary_quote" :name="item.secondary_document_name" /></blockquote>
              </li>
            </ul>
          </article>

          <h3>{{ t('cases.contradictions') }}</h3>
          <p v-if="!detail.contradictions.length" class="control-help">{{ t('cases.no_contradictions') }}</p>
          <article v-for="item in detail.contradictions" :key="item.key" class="contradiction">
            <strong>{{ item.label }}</strong>
            <ul>
              <li v-for="(entry, index) in item.values" :key="index">
                <b>{{ entry.value }} {{ entry.unit }}</b> — {{ entry.document_name }}<template v-if="entry.page">, {{ t('cases.page', { page: entry.page }) }}</template>
                <blockquote>«{{ entry.quote }}» <ShowInDocument :document-id="entry.document_id" :page="entry.page" :quote="entry.quote" :name="entry.document_name" /></blockquote>
              </li>
            </ul>
          </article>

          <h3>{{ t('cases.timeline') }}</h3>
          <p v-if="!detail.timeline.length" class="control-help">{{ t('cases.no_timeline') }}</p>
          <ol class="timeline">
            <li v-for="(entry, index) in detail.timeline" :key="index">
              <b>{{ entry.date }}</b> · {{ entry.label }} — {{ entry.document_name }}
              <blockquote>«{{ entry.quote }}» <ShowInDocument :document-id="entry.document_id" :page="entry.page" :quote="entry.quote" :name="entry.document_name" /></blockquote>
            </li>
          </ol>

          <h3>{{ t('cases.parties') }}</h3>
          <p v-if="!detail.parties.length" class="control-help">{{ t('cases.no_parties') }}</p>
          <ul>
            <li v-for="party in detail.parties" :key="party.number">
              <b>{{ party.number }}</b> · {{ t(`cases.kind.${party.kind}`) }}
              — {{ party.documents.map((doc) => doc.filename).join(', ') }}
              <blockquote>…{{ party.context }}…</blockquote>
            </li>
          </ul>

          <h3>{{ t('cases.facts') }}</h3>
          <p v-if="!detail.facts.length" class="control-help">{{ t('cases.no_facts') }}</p>
          <table v-if="detail.facts.length" class="facts-table">
            <thead>
              <tr><th></th><th>{{ t('cases.fact_value') }}</th><th>{{ t('cases.fact_source') }}</th><th></th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="fact in detail.facts" :key="fact.id">
                <td>{{ fact.label }}</td>
                <td>{{ fact.value }} {{ fact.unit }}</td>
                <td>{{ fact.document_name }}<template v-if="fact.page">, {{ t('cases.page', { page: fact.page }) }}</template><br /><small>«{{ fact.quote }}»</small> <ShowInDocument v-if="!fact.manual" :document-id="fact.document_id" :page="fact.page" :quote="fact.quote" :name="fact.document_name" /></td>
                <td>{{ fact.manual ? t('cases.manual') : fact.reliable ? t('cases.confirmed') : t('cases.unconfirmed') }}</td>
                <td class="fact-actions">
                  <button class="button" type="button" @click="editFact(fact)">{{ t('cases.edit_fact') }}</button>
                  <button class="button danger-text" type="button" @click="deleteFact(fact.id)">{{ t('cases.delete_fact') }}</button>
                </td>
              </tr>
            </tbody>
          </table>
          <button v-if="!factForm && detail.documents.length" class="button" type="button" data-testid="add-fact" @click="newFact">
            {{ t('cases.add_fact') }}
          </button>
          <form v-if="factForm" class="fact-form" data-testid="fact-form" @submit.prevent="saveFact">
            <label>{{ t('cases.fact_document') }}
              <select v-model="factForm.document_id" :disabled="editingFactId !== null">
                <option v-for="doc in detail.documents" :key="doc.document_id" :value="doc.document_id">{{ doc.filename }}</option>
              </select>
            </label>
            <label>{{ t('cases.fact_key') }}
              <select v-model="factForm.key">
                <option v-for="key in factKeys" :key="key" :value="key">{{ t(`cases.fact_label.${key}`) }}</option>
              </select>
            </label>
            <label>{{ t('cases.fact_value') }}
              <input v-model="factForm.value" required maxlength="60" :type="['contract_date', 'due_date', 'delivery_date'].includes(factForm.key) ? 'date' : 'text'" />
            </label>
            <label>{{ t('cases.fact_unit') }} <input v-model="factForm.unit" maxlength="20" /></label>
            <label>{{ t('cases.fact_page') }} <input v-model.number="factForm.page" type="number" min="1" /></label>
            <label class="wide">{{ t('cases.fact_note') }} <input v-model="factForm.note" maxlength="400" /></label>
            <p class="control-help wide">{{ t('cases.fact_value_hint') }}</p>
            <div class="inline-form wide">
              <button class="button primary" type="submit" :disabled="!factForm.value.trim()">{{ t('cases.save') }}</button>
              <button class="button" type="button" @click="factForm = null">{{ t('common.cancel') }}</button>
            </div>
          </form>
        </div>
      </section>

      <section class="panel">
        <div class="panel-body">
          <h3>{{ t('cases.ask') }}</h3>
          <form class="library-form" @submit.prevent="ask">
            <label class="visually-hidden" for="case-question">{{ t('cases.ask') }}</label>
            <textarea id="case-question" v-model="question" rows="2" maxlength="1000" :placeholder="t('cases.ask_placeholder')" />
            <label class="inline-check"><input v-model="pseudonymize" type="checkbox" /> <span>{{ t('library.pseudonymize') }}</span></label>
            <button class="button primary" type="submit" :disabled="asking || !question.trim() || !detail.documents.length">{{ t('cases.ask_action') }}</button>
          </form>
          <div v-if="answer" aria-live="polite">
            <article v-for="(conclusion, index) in answer.conclusions ?? []" :key="index">
              <p><strong v-if="conclusion.requires_review">{{ t('library.review') }}: </strong>{{ conclusion.observation }}</p>
              <blockquote v-for="(citation, cIndex) in conclusion.citations" :key="cIndex">
                «{{ citation.quote }}»<footer>{{ citation.document_name }}<template v-if="citation.page"> · {{ t('cases.page', { page: citation.page }) }}</template> <ShowInDocument :document-id="citation.document_id" :page="citation.page" :quote="citation.quote" :name="citation.document_name" /></footer>
              </blockquote>
            </article>
            <p v-if="!answer.conclusions?.length">{{ answer.answer }}</p>
            <AnswerFeedback
              scope="case"
              :question="askedQuestion"
              :answer="answerText(answer.answer, answer.conclusions)"
              :case-id="caseId"
              :source-document-ids="citedDocumentIds(answer.conclusions)"
            />
          </div>
        </div>
      </section>

      <div class="danger-zone">
        <button class="button danger-text" type="button" :disabled="busy" @click="removeCase">{{ t('cases.delete') }}</button>
      </div>
    </template>
  </main>
</template>

<style scoped>
.inline-form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.inline-form input, .inline-form select { flex: 1 1 220px; }
.inline-check { display: flex; gap: 8px; align-items: flex-start; font-weight: 400; color: var(--text); }
.library-form { display: grid; gap: 12px; }

.case-cards { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.case-card {
  display: grid; grid-template-columns: 1fr auto auto; align-items: center; gap: 16px;
  padding: 14px 16px; border: 1px solid var(--border-soft); border-radius: var(--radius-md);
  background: var(--surface-2); color: var(--text); text-decoration: none;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.case-card:hover { border-color: var(--accent); background: var(--accent-soft); }
.case-card-name { font-weight: 600; }
.case-card-meta { color: var(--text-soft); font-size: var(--font-size-small); white-space: nowrap; }
.case-card-arrow { color: var(--muted); }
.case-card:hover .case-card-arrow { color: var(--accent); }

.back-link { justify-self: start; font-size: var(--font-size-small); }
.case-title { align-items: center; justify-content: space-between; }
.case-title h2 { margin: 0; }
.empty-note {
  padding: 14px 16px; border: 1px dashed var(--border); border-radius: var(--radius-md);
  color: var(--text-soft); font-size: var(--font-size-small);
}
.case-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.case-list li { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.doc-list li { padding: 10px 12px; border: 1px solid var(--border-soft); border-radius: var(--radius-md); background: var(--surface-2); }
.doc-list .doc-name { font-weight: 600; flex: 1 1 auto; }
.doc-list .control-help { margin: 0; }
.case-actions .spacer { flex: 1 1 auto; }
.case-actions .report-format { flex: 0 0 160px; }

.contradiction {
  border-left: 3px solid var(--danger); border-radius: 0 var(--radius-md) var(--radius-md) 0;
  padding: 10px 14px; background: var(--danger-soft);
}
.contradiction ul { margin: 8px 0 0; padding-left: 18px; }
small { color: var(--muted); }
.timeline { margin: 0; padding-left: 20px; display: grid; gap: 10px; }
.facts-table { width: 100%; min-width: 0; border-collapse: collapse; }
.facts-table th, .facts-table td { text-align: left; padding: 8px; border-bottom: 1px solid var(--border-soft); vertical-align: top; }
.facts-table th { color: var(--text-soft); font-size: var(--font-size-small); font-weight: 600; }
.extract-error { color: var(--danger); }
.fact-actions { white-space: nowrap; }
.fact-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px 12px; }
.fact-form label { display: grid; gap: 4px; }
.fact-form .wide { grid-column: 1 / -1; }
.danger-zone { display: flex; justify-content: flex-end; }
@media (max-width: 680px) {
  .case-actions .spacer { display: none; }
  .case-actions .report-format { flex: 1 1 100%; }
  .case-card { grid-template-columns: 1fr auto; }
  .case-card-meta { grid-column: 1; grid-row: 2; }
  .case-card-arrow { grid-row: 1 / span 2; grid-column: 2; }
}
</style>
