<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { casesApi } from '@/api/cases'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useDocumentsStore } from '@/stores/documents'
import type { AIChatMessageLike, CaseDeadline, CaseDetail, CaseReview, CaseSummary, LibraryAskResponse } from '@/types/document'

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
const progress = ref<{ current: number; total: number } | null>(null)
const question = ref('')
const pseudonymize = ref(false)
const asking = ref(false)
const answer = ref<LibraryAskResponse | null>(null)
const chatHistory = ref<AIChatMessageLike[]>([])
const reportFormat = ref<'html' | 'md'>('html')

const caseId = computed(() => (route.params.id ? Number(route.params.id) : null))
const available = computed(() => {
  const inCase = new Set(detail.value?.documents.map((doc) => doc.document_id))
  return store.documents.filter((doc) => doc.status === 'processed' && !inCase.has(doc.id))
})
const busy = computed(() => progress.value !== null)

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

async function removeDocument(documentId: number): Promise<void> {
  if (caseId.value === null) return
  const updated = await guarded(() => casesApi.removeDocument(caseId.value as number, documentId))
  if (updated) {
    detail.value = updated
    caseReview.value = await guarded(() => casesApi.review(caseId.value as number))
  }
}

// One request per document keeps every call short, so a slow local model cannot time one out.
async function analyze(): Promise<void> {
  if (caseId.value === null || !detail.value) return
  const documents = detail.value.documents.filter((doc) => doc.status === 'processed')
  for (const [index, doc] of documents.entries()) {
    progress.value = { current: index + 1, total: documents.length }
    const updated = await guarded(() => casesApi.extract(caseId.value as number, doc.document_id))
    if (!updated) break
    detail.value = updated
  }
  progress.value = null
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
</script>

<template>
  <main class="cases-page">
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
        <p v-if="!cases.length" class="control-help">{{ t('cases.empty') }}</p>
        <ul class="case-list">
          <li v-for="item in cases" :key="item.id">
            <RouterLink :to="`/cases/${item.id}`">{{ item.name }}</RouterLink>
            <span class="control-help">{{ t('cases.documents_count', { count: item.documents_count }) }}</span>
          </li>
        </ul>

        <h3>{{ t('cases.deadlines_title') }}</h3>
        <p v-if="!deadlines.length" class="control-help">{{ t('cases.deadlines_empty') }}</p>
        <ul v-else class="case-list">
          <li v-for="(d, idx) in deadlines" :key="`${d.case_id}-${d.document_id}-${idx}`">
            <span :class="['deadline-badge', d.status]">{{ t(`cases.deadline_status.${d.status}`) }}</span>
            <b>{{ d.date }}</b> · {{ d.label }} —
            <RouterLink :to="`/cases/${d.case_id}`">{{ d.case_name }}</RouterLink>
            ({{ d.document_name }})
            <blockquote>«{{ d.quote }}»</blockquote>
          </li>
        </ul>
      </div>
    </section>

    <!-- One case -->
    <template v-else-if="detail">
      <section class="panel">
        <div class="panel-body">
          <RouterLink to="/cases">← {{ t('cases.back') }}</RouterLink>
          <h2>{{ detail.name }}</h2>

          <h3>{{ t('cases.documents') }}</h3>
          <ul class="case-list">
            <li v-for="doc in detail.documents" :key="doc.document_id">
              <span>{{ doc.filename }}</span>
              <span v-if="doc.facts_extracted" class="control-help">✓ {{ t('cases.extracted') }}</span>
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
          </div>
          <div class="inline-form">
            <button class="button primary" type="button" :disabled="busy || !detail.documents.length" @click="analyze">
              {{ progress ? t('cases.analyzing', progress) : t('cases.analyze') }}
            </button>
            <select v-model="reportFormat" aria-label="Report format">
              <option value="html">HTML</option>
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
                <blockquote>«{{ item.primary_quote }}»</blockquote>
              </li>
              <li>
                <b>{{ item.secondary_document_name }}</b><template v-if="item.secondary_page">, {{ t('cases.page', { page: item.secondary_page }) }}</template>
                <blockquote>«{{ item.secondary_quote }}»</blockquote>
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
                <blockquote>«{{ entry.quote }}»</blockquote>
              </li>
            </ul>
          </article>

          <h3>{{ t('cases.timeline') }}</h3>
          <p v-if="!detail.timeline.length" class="control-help">{{ t('cases.no_timeline') }}</p>
          <ol class="timeline">
            <li v-for="(entry, index) in detail.timeline" :key="index">
              <b>{{ entry.date }}</b> · {{ entry.label }} — {{ entry.document_name }}
              <blockquote>«{{ entry.quote }}»</blockquote>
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
          <table v-if="detail.facts.length" class="facts-table">
            <thead>
              <tr><th></th><th>{{ t('cases.fact_value') }}</th><th>{{ t('cases.fact_source') }}</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="fact in detail.facts" :key="fact.id">
                <td>{{ fact.label }}</td>
                <td>{{ fact.value }} {{ fact.unit }}</td>
                <td>{{ fact.document_name }}<template v-if="fact.page">, {{ t('cases.page', { page: fact.page }) }}</template><br /><small>«{{ fact.quote }}»</small></td>
                <td>{{ fact.reliable ? t('cases.confirmed') : t('cases.unconfirmed') }}</td>
              </tr>
            </tbody>
          </table>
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
                «{{ citation.quote }}»<footer>{{ citation.document_name }}<template v-if="citation.page"> · {{ t('cases.page', { page: citation.page }) }}</template></footer>
              </blockquote>
            </article>
            <p v-if="!answer.conclusions?.length">{{ answer.answer }}</p>
          </div>
          <button class="button danger-text" type="button" :disabled="busy" @click="removeCase">{{ t('cases.delete') }}</button>
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.cases-page { display: grid; gap: 24px; max-width: 960px; margin: 0 auto; padding: 24px; }
.panel-body, .library-form { display: grid; gap: 12px; }
.inline-form { display: flex; gap: 8px; flex-wrap: wrap; }
.inline-form input, .inline-form select { flex: 1 1 220px; }
.inline-check { display: flex; gap: 8px; align-items: flex-start; }
.case-list { list-style: none; padding: 0; display: grid; gap: 8px; }
.case-list li { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.contradiction { border-left: 4px solid #d1242f; padding: 4px 12px; background: rgba(209, 36, 47, 0.06); }
.deadline-badge { padding: 2px 8px; border-radius: 12px; font-size: 0.85em; font-weight: 600; }
.deadline-badge.overdue { background: rgba(209, 36, 47, 0.14); color: #cf222e; }
.deadline-badge.soon { background: rgba(191, 135, 0, 0.16); color: #9a6700; }
.deadline-badge.later { background: rgba(9, 105, 218, 0.12); color: #0969da; }
blockquote { margin: 4px 0; padding-left: 12px; border-left: 3px solid var(--border, #d0d7de); }
blockquote footer, small { opacity: 0.75; }
.facts-table { width: 100%; border-collapse: collapse; }
.facts-table th, .facts-table td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border, #d0d7de); vertical-align: top; }
</style>
