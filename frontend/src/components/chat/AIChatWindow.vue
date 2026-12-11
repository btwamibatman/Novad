<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import ShowInDocument from '@/components/documents/ShowInDocument.vue'
import AnswerFeedback from '@/components/common/AnswerFeedback.vue'
import { answerText } from '@/utils/answerText'

import { useDocumentChat } from '@/composables/useDocumentChat'
import { useDocumentsStore } from '@/stores/documents'
import type { AIChatMode } from '@/types/document'

interface DragState {
  pointerId: number
  offsetX: number
  offsetY: number
}

const { t } = useI18n()
const documentsStore = useDocumentsStore()
const chat = useDocumentChat()
const emit = defineEmits<{ 'update:open': [value: boolean] }>()
const popup = ref<HTMLElement | null>(null)
const dragHandle = ref<HTMLElement | null>(null)
const input = ref<HTMLTextAreaElement | null>(null)
const messageList = ref<HTMLElement | null>(null)
const question = ref('')
const mode = ref<AIChatMode>('question')
let drag: DragState | null = null

const positioned = computed(() => Boolean(chat.position.value) && !chat.maximized.value)
const style = computed(() =>
  positioned.value && chat.position.value
    ? {
        left: `${chat.position.value.left}px`,
        top: `${chat.position.value.top}px`,
      }
    : {},
)
const disabled = computed(
  () => !chat.selectedDocument.value || documentsStore.busy || chat.asking.value,
)
const stateText = computed(() =>
  chat.selectedDocument.value
    ? t('chat.answering_from', { id: chat.selectedDocument.value.id })
    : t('chat.analyze_first'),
)

function move(left: number, top: number): void {
  if (!popup.value) return
  const rect = popup.value.getBoundingClientRect()
  const margin = 8
  const maxLeft = Math.max(margin, window.innerWidth - rect.width - margin)
  const maxTop = Math.max(margin, window.innerHeight - rect.height - margin)
  chat.position.value = {
    left: Math.min(Math.max(margin, left), maxLeft),
    top: Math.min(Math.max(margin, top), maxTop),
  }
}

function stopDrag(event?: PointerEvent): void {
  if (!drag || (event && event.pointerId !== drag.pointerId)) return
  if (dragHandle.value?.hasPointerCapture(drag.pointerId)) {
    dragHandle.value.releasePointerCapture(drag.pointerId)
  }
  drag = null
  document.body.classList.remove('ai-chat-dragging')
}

function startDrag(event: PointerEvent): void {
  const target = event.target as Element
  if (
    chat.maximized.value ||
    event.button !== 0 ||
    target.closest('button, input, select, textarea, a') ||
    !popup.value
  ) {
    return
  }
  const rect = popup.value.getBoundingClientRect()
  drag = {
    pointerId: event.pointerId,
    offsetX: event.clientX - rect.left,
    offsetY: event.clientY - rect.top,
  }
  move(rect.left, rect.top)
  dragHandle.value?.setPointerCapture(event.pointerId)
  document.body.classList.add('ai-chat-dragging')
  event.preventDefault()
}

function continueDrag(event: PointerEvent): void {
  if (!drag || event.pointerId !== drag.pointerId) return
  move(event.clientX - drag.offsetX, event.clientY - drag.offsetY)
}

function toggleMaximized(): void {
  stopDrag()
  chat.maximized.value = !chat.maximized.value
  if (!chat.maximized.value && chat.position.value) {
    move(chat.position.value.left, chat.position.value.top)
  }
}

async function toggleOpen(): Promise<void> {
  chat.open.value = !chat.open.value
  if (chat.open.value) {
    await nextTick()
    input.value?.focus()
  }
}

defineExpose({ toggleOpen })
watch(chat.open, (value) => emit('update:open', value))

function changeDocument(event: Event): void {
  chat.abortRequest()
  const value = Number((event.target as HTMLSelectElement).value)
  chat.selectedDocumentId.value = value || null
}

async function submit(): Promise<void> {
  const currentQuestion = question.value.trim() || (mode.value === 'question' ? '' : t(`chat.mode.${mode.value}`))
  if (!currentQuestion.trim()) return
  question.value = ''
  await chat.ask(currentQuestion, mode.value)
}

function keepInsideViewport(): void {
  if (!chat.maximized.value && chat.position.value) {
    move(chat.position.value.left, chat.position.value.top)
  }
}

function stopDragOnBlur(): void {
  stopDrag()
}

watch(
  () => [chat.messages.value, chat.status.value],
  async () => {
    await nextTick()
    if (messageList.value) {
      messageList.value.scrollTop = messageList.value.scrollHeight
    }
  },
  { deep: true },
)

onMounted(async () => {
  window.addEventListener('blur', stopDragOnBlur)
  window.addEventListener('resize', keepInsideViewport)
})

onBeforeUnmount(() => {
  window.removeEventListener('blur', stopDragOnBlur)
  window.removeEventListener('resize', keepInsideViewport)
  chat.clearSessionMessages()
  stopDrag()
})
</script>

<template>
  <section
    v-show="chat.open.value"
    ref="popup"
    class="ai-chat-popup"
    :class="{ positioned, maximized: chat.maximized.value }"
    :style="style"
    :aria-label="t('chat.label')"
  >
    <div
      ref="dragHandle"
      class="ai-chat-head"
      @pointerdown="startDrag"
      @pointermove="continueDrag"
      @pointerup="stopDrag"
      @pointercancel="stopDrag"
    >
      <div>
        <h2 class="panel-title">{{ t('chat.title') }}</h2>
        <p class="ai-chat-subtitle">{{ stateText }}</p>
      </div>
      <div class="ai-chat-head-actions">
        <button
          class="button small icon-btn"
          type="button"
          :aria-label="t(chat.maximized.value ? 'chat.restore' : 'chat.maximize')"
          :title="t(chat.maximized.value ? 'chat.restore' : 'chat.maximize')"
          @click="toggleMaximized"
        >
          <span aria-hidden="true">{{ chat.maximized.value ? '❐' : '⛶' }}</span>
        </button>
        <button
          class="button small icon-btn"
          type="button"
          :aria-label="t('chat.close')"
          @click="chat.open.value = false"
        >
          ×
        </button>
      </div>
    </div>
    <div class="ai-chat-body">
      <div class="ai-chat-context">
        <select
          class="select"
          :value="chat.selectedDocumentId.value ?? ''"
          :aria-label="t('chat.document_select')"
          :disabled="!chat.processedDocuments.value.length"
          @change="changeDocument"
        >
          <option v-if="!chat.processedDocuments.value.length" value="">
            {{ t('chat.no_processed') }}
          </option>
          <option
            v-for="document in chat.processedDocuments.value"
            :key="document.id"
            :value="document.id"
          >
            #{{ document.id }} {{ document.filename }}
          </option>
        </select>
        <p class="control-help">
          {{ t('chat.local_processing') }}
        </p>
      </div>
      <div ref="messageList" class="ai-chat-messages">
        <div v-if="!chat.selectedDocument.value" class="empty">
          {{ t('chat.processed_appear') }}
          <RouterLink v-if="!documentsStore.processedDocuments.length" class="chat-docs-link" to="/documents" @click="chat.open.value = false">{{ t('empty.go_documents') }}</RouterLink>
        </div>
        <div v-else-if="!chat.messages.value.length" class="empty">
          {{ t('chat.ask_question') }}
        </div>
        <div
          v-for="(message, index) in chat.messages.value"
          v-else
          :key="`${message.role}-${index}`"
          class="ai-chat-message"
          :class="message.role"
        >
          <template v-if="message.conclusions?.length">
            <article v-for="(conclusion, conclusionIndex) in message.conclusions" :key="conclusionIndex" class="conclusion">
              <strong>{{ t(conclusion.requires_review ? 'chat.needs_review' : 'chat.observation') }}</strong>
              <p>{{ conclusion.observation }}</p>
              <blockquote v-for="(citation, citationIndex) in conclusion.citations" :key="citationIndex">
                {{ citation.quote }}
                <small>{{ citation.page ? t('chat.page', { page: citation.page }) : t('chat.page_unknown') }} · {{ t(citation.text_matched ? 'chat.quote_matched' : 'chat.quote_unmatched') }}</small>
                <ShowInDocument :document-id="citation.document_id ?? chat.selectedDocumentId.value" :page="citation.page" :quote="citation.quote" />
              </blockquote>
              <p v-if="conclusion.suggestion"><strong>{{ t('chat.suggestion') }}</strong> {{ conclusion.suggestion }}</p>
            </article>
            <small>{{ t('chat.evidence_help') }}</small>
            <p v-if="message.limitations?.length">{{ message.limitations.join(' ') }}</p>
          </template>
          <template v-else>{{ message.content }}</template>
          <AnswerFeedback
            v-if="message.role === 'assistant' && chat.messages.value[index - 1]?.role === 'user'"
            scope="document_chat"
            :question="chat.messages.value[index - 1]!.content"
            :answer="answerText(message.content, message.conclusions)"
            :document-id="chat.selectedDocumentId.value"
          />
        </div>
        <div v-if="chat.status.value === 'processing'" class="chat-status" role="status">
          <span class="chat-spinner" aria-hidden="true"></span>
          <div>
            <strong>{{ t('chat.processing') }}</strong>
            <p aria-live="off">{{ t('chat.elapsed', { seconds: chat.elapsedSeconds.value }) }}</p>
            <p>{{ t(chat.elapsedSeconds.value >= 20 ? 'chat.slow_request' : 'chat.processing_help') }}</p>
          </div>
        </div>
        <div v-else-if="chat.status.value === 'error'" class="chat-status chat-error" role="alert">
          <div>
            <strong>{{ t('chat.failed') }}</strong>
            <p>{{ chat.errorMessage.value }}</p>
            <button class="button small" type="button" @click="chat.retry">{{ t('chat.retry') }}</button>
          </div>
        </div>
        <p v-else-if="chat.status.value === 'success'" class="chat-complete" role="status">{{ t('chat.completed') }}</p>
      </div>
      <form class="ai-chat-form" :aria-busy="chat.asking.value" @submit.prevent="submit">
        <label class="chat-mode">
          {{ t('chat.mode_label') }}
          <select v-model="mode" class="select" :disabled="disabled">
            <option value="question">{{ t('chat.mode.question') }}</option>
            <option value="analysis">{{ t('chat.mode.analysis') }}</option>
            <option value="suggestions">{{ t('chat.mode.suggestions') }}</option>
          </select>
          <small v-if="mode !== 'question'">{{ t('chat.full_analysis_help') }}</small>
        </label>
        <textarea
          ref="input"
          v-model="question"
          class="field ai-chat-input"
          rows="3"
          maxlength="1000"
          :placeholder="t('chat.placeholder')"
          :disabled="disabled"
        ></textarea>
        <button class="button primary" type="submit" :disabled="disabled || (mode === 'question' && !question.trim())">
          {{ t(chat.asking.value ? 'chat.working' : 'chat.send') }}
        </button>
      </form>
    </div>
  </section>
  <button
    class="ai-chat-toggle"
    type="button"
    :aria-label="t('chat.open')"
    @click="toggleOpen"
  >
    AI
  </button>
</template>

<style scoped>
.chat-status { display: flex; align-items: flex-start; gap: 10px; padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); color: var(--text); }
.chat-status p { margin: 4px 0 8px; }
.chat-error { border-color: var(--danger); }
.chat-error strong { color: var(--danger); }
.chat-complete { color: var(--text-soft); margin: 8px 0 0; font-size: var(--font-size-small); }
.chat-spinner { width: 18px; height: 18px; flex: 0 0 auto; margin-top: 2px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; }
.chat-mode { grid-column: 1 / -1; display: grid; gap: 4px; }
.conclusion + .conclusion { margin-top: 16px; }
.conclusion p { margin: 6px 0; }
.conclusion blockquote { margin: 8px 0; padding-left: 10px; border-left: 2px solid currentColor; }
.conclusion small { display: block; opacity: 0.75; }
.ai-chat-context {
  display: grid;
  gap: 8px;
}

.ai-chat-context .control-help {
  margin: 0;
}
</style>
