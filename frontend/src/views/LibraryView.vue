<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import ShowInDocument from '@/components/documents/ShowInDocument.vue'
import AnswerFeedback from '@/components/common/AnswerFeedback.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { answerText, citedDocumentIds } from '@/utils/answerText'

import { libraryApi } from '@/api/library'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useToasts } from '@/composables/useToasts'
import { useDocumentsStore } from '@/stores/documents'
import type { AIChatMessageLike, LibraryAskResponse, PseudonymizedDocument } from '@/types/document'

const { t } = useI18n()
const store = useDocumentsStore()
const { handle } = useApiErrorHandler()
const { show } = useToasts()

const question = ref('')
const pseudonymize = ref(false)
const asking = ref(false)
const result = ref<LibraryAskResponse | null>(null)
const history = ref<AIChatMessageLike[]>([])
const askedQuestion = ref('')

const processed = computed(() => store.documents.filter((doc) => doc.status === 'processed'))
const pseudoDocumentId = ref<number | null>(null)
const pseudoBusy = ref(false)
const pseudo = ref<PseudonymizedDocument | null>(null)
const confirmKeyDownload = ref(false)
const restoreText = ref('')
const restoreKey = ref('')
const restored = ref('')

onMounted(() => {
  if (!store.documents.length) void store.load()
})

async function ask(): Promise<void> {
  if (!question.value.trim() || asking.value) return
  const trimmed = question.value.trim()
  asking.value = true
  try {
    const res = await libraryApi.ask({
      question: trimmed,
      history: history.value.slice(-10),
      pseudonymize: pseudonymize.value,
    })
    result.value = res
    askedQuestion.value = trimmed
    const reply = res.answer || res.conclusions?.map((c) => c.observation).join(' ') || ''
    history.value = [
      ...history.value,
      { role: 'user' as const, content: trimmed },
      { role: 'assistant' as const, content: reply },
    ].slice(-10)
  } catch (error) {
    result.value = null
    handle(error)
  } finally {
    asking.value = false
  }
}

async function createPseudonymizedCopy(): Promise<void> {
  if (pseudoDocumentId.value === null) return
  pseudoBusy.value = true
  confirmKeyDownload.value = false
  try {
    pseudo.value = await libraryApi.pseudonymize(pseudoDocumentId.value)
    restoreText.value = pseudo.value.text
    restoreKey.value = JSON.stringify(pseudo.value.mapping, null, 2)
    restored.value = ''
  } catch (error) {
    pseudo.value = null
    handle(error)
  } finally {
    pseudoBusy.value = false
  }
}

function downloadKeyConfirmed(): void {
  if (!pseudo.value) return
  confirmKeyDownload.value = false
  download(`${pseudo.value.filename}.key.json`, JSON.stringify(pseudo.value.mapping, null, 2), 'application/json')
}

function download(name: string, content: string, type: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

async function restore(): Promise<void> {
  let mapping: Record<string, string>
  try {
    mapping = JSON.parse(restoreKey.value)
  } catch {
    show(t('library.restore.bad_key'), 'error')
    return
  }
  try {
    const response = await libraryApi.restore(restoreText.value, mapping)
    restored.value = response.text
    show(t('library.restore.done', { count: response.restored_count }), 'success')
  } catch (error) {
    handle(error)
  }
}
</script>

<template>
  <main class="library-page page-stack">
    <section class="panel">
      <div class="panel-body">
        <h2>{{ t('library.title') }}</h2>
        <p class="section-help">{{ t('library.intro') }}</p>
        <EmptyState
          v-if="!processed.length && !store.loading"
          :title="t('empty.library_title')"
          :text="t('empty.library_text')"
        >
          <RouterLink class="button primary" to="/documents">{{ t('empty.go_documents') }}</RouterLink>
        </EmptyState>
        <form v-else class="library-form" @submit.prevent="ask">
          <label for="library-question">{{ t('library.question') }}</label>
          <textarea id="library-question" v-model="question" rows="3" maxlength="1000" :placeholder="t('library.placeholder')" />
          <label class="library-check">
            <input v-model="pseudonymize" type="checkbox" />
            <span>{{ t('library.pseudonymize') }}</span>
          </label>
          <button class="button primary" type="submit" :disabled="asking || !question.trim()">
            {{ asking ? t('library.asking') : t('library.ask') }}
          </button>
        </form>

        <div v-if="result" class="library-result" aria-live="polite">
          <p class="control-help">
            {{ t('library.searched', { searched: result.documents_searched, total: result.documents_total }) }}
            <template v-if="result.privacy_applied"> {{ t('library.privacy', { count: result.masked_entity_count }) }}</template>
          </p>
          <article v-for="(conclusion, index) in result.conclusions ?? []" :key="index" class="library-conclusion">
            <p>
              <strong v-if="conclusion.requires_review">{{ t('library.review') }}: </strong>{{ conclusion.observation }}
            </p>
            <blockquote v-for="(citation, cIndex) in conclusion.citations" :key="cIndex">
              «{{ citation.quote }}»
              <footer>
                {{ citation.document_name ?? '' }}<template v-if="citation.page"> · {{ t('library.page', { page: citation.page }) }}</template>
                <template v-if="!citation.text_matched"> · {{ t('library.not_found') }}</template>
                <ShowInDocument :document-id="citation.document_id" :page="citation.page" :quote="citation.quote" :name="citation.document_name" />
              </footer>
            </blockquote>
          </article>
          <p v-if="!result.conclusions?.length">{{ result.answer }}</p>
          <AnswerFeedback
            scope="library"
            :question="askedQuestion"
            :answer="answerText(result.answer, result.conclusions)"
            :source-document-ids="citedDocumentIds(result.conclusions)"
          />
          <ul v-if="result.limitations?.length" class="control-help">
            <li v-for="item in result.limitations" :key="item">{{ item }}</li>
          </ul>
          <h3>{{ t('library.sources') }}</h3>
          <ul>
            <li v-for="source in result.sources" :key="source.document_id">{{ source.filename }} ({{ source.chunks_used }})</li>
          </ul>
        </div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-body">
        <h2>{{ t('library.pseudo.title') }}</h2>
        <p class="section-help">{{ t('library.pseudo.intro') }}</p>
        <label for="pseudo-document">{{ t('library.pseudo.document') }}</label>
        <div class="inline-row">
          <select id="pseudo-document" v-model="pseudoDocumentId">
            <option :value="null" disabled>—</option>
            <option v-for="doc in processed" :key="doc.id" :value="doc.id">{{ doc.filename }}</option>
          </select>
          <button class="button primary" type="button" :disabled="pseudoBusy || pseudoDocumentId === null" @click="createPseudonymizedCopy">
            {{ t('library.pseudo.create') }}
          </button>
        </div>
        <template v-if="pseudo">
          <p class="control-help">{{ t('library.pseudo.entities', { count: pseudo.entity_count }) }}</p>
          <button class="button" type="button" @click="download(`${pseudo.filename}.pseudonymized.txt`, pseudo.text, 'text/plain')">{{ t('library.pseudo.download_text') }}</button>
          <button class="button" type="button" data-testid="request-key-download" @click="confirmKeyDownload = true">{{ t('library.pseudo.download_key') }}</button>
          <div v-if="confirmKeyDownload" class="key-warning" role="alert">
            <p>{{ t('library.pseudo.key_warning') }}</p>
            <div class="inline-actions">
              <button class="button primary" type="button" data-testid="confirm-key-download" @click="downloadKeyConfirmed">{{ t('library.pseudo.confirm_download_key') }}</button>
              <button class="button" type="button" @click="confirmKeyDownload = false">{{ t('library.pseudo.cancel_download') }}</button>
            </div>
          </div>
        </template>

        <h3>{{ t('library.restore.title') }}</h3>
        <label for="restore-text">{{ t('library.restore.text') }}</label>
        <textarea id="restore-text" v-model="restoreText" rows="5" />
        <label for="restore-key">{{ t('library.restore.key') }}</label>
        <textarea id="restore-key" v-model="restoreKey" rows="4" />
        <button class="button" type="button" :disabled="!restoreText || !restoreKey" @click="restore">{{ t('library.restore.action') }}</button>
        <pre v-if="restored" class="library-restored">{{ restored }}</pre>
      </div>
    </section>
  </main>
</template>

<style scoped>
.library-form { display: grid; gap: 12px; }
.library-check { display: flex; gap: 8px; align-items: flex-start; font-weight: 400; color: var(--text); }
.inline-row { display: flex; gap: 8px; flex-wrap: wrap; }
.inline-row select { flex: 1 1 260px; }
.library-conclusion { border-top: 1px solid var(--border-soft); padding-top: 12px; }
.library-restored {
  white-space: pre-wrap; word-break: break-word; margin: 0;
  padding: 12px; border: 1px solid var(--border-soft); border-radius: var(--radius-md); background: var(--surface-2);
}
.key-warning { padding: 12px 14px; border-left: 3px solid var(--warning); border-radius: 0 var(--radius-md) var(--radius-md) 0; background: var(--warning-soft); }
</style>
