<script setup lang="ts">
import { ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { feedbackApi, type FeedbackScope, type FeedbackVerdict } from '@/api/feedback'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'

const props = defineProps<{
  scope: FeedbackScope
  question: string
  answer: string
  documentId?: number | null
  caseId?: number | null
  sourceDocumentIds?: number[]
}>()

const { t } = useI18n()
const { handle } = useApiErrorHandler()
const state = ref<'idle' | 'commenting' | 'sending' | FeedbackVerdict>('idle')
const comment = ref('')
const fieldId = `feedback-${useId()}`

// A new answer in the same place gets a fresh, unrated control.
watch(
  () => [props.question, props.answer],
  () => {
    state.value = 'idle'
    comment.value = ''
  },
)

async function send(verdict: FeedbackVerdict): Promise<void> {
  if (!props.question.trim() || !props.answer.trim()) return
  const previous = state.value
  state.value = 'sending'
  try {
    await feedbackApi.create({
      scope: props.scope,
      verdict,
      question: props.question,
      answer: props.answer,
      comment: verdict === 'wrong' ? comment.value : '',
      document_id: props.documentId ?? null,
      case_id: props.caseId ?? null,
      source_document_ids: props.sourceDocumentIds ?? [],
    })
    state.value = verdict
  } catch (error) {
    state.value = previous
    handle(error)
  }
}
</script>

<template>
  <div class="answer-feedback" data-testid="answer-feedback">
    <p v-if="state === 'wrong' || state === 'helpful'" class="feedback-done" role="status">
      {{ t(state === 'wrong' ? 'feedback.thanks_wrong' : 'feedback.thanks_helpful') }}
    </p>
    <form v-else-if="state === 'commenting' || (state === 'sending' && comment)" class="feedback-form" @submit.prevent="send('wrong')">
      <label :for="fieldId">{{ t('feedback.what_wrong') }}</label>
      <textarea
        :id="fieldId"
        v-model="comment"
        rows="2"
        maxlength="2000"
        :placeholder="t('feedback.comment_placeholder')"
        :disabled="state === 'sending'"
      ></textarea>
      <div class="feedback-actions">
        <button class="button small primary" type="submit" :disabled="state === 'sending'">{{ t('feedback.send') }}</button>
        <button class="button small" type="button" :disabled="state === 'sending'" @click="state = 'idle'; comment = ''">{{ t('common.cancel') }}</button>
      </div>
    </form>
    <div v-else class="feedback-actions">
      <span class="feedback-label">{{ t('feedback.question') }}</span>
      <button class="button small ghost" type="button" :disabled="state === 'sending'" @click="send('helpful')">{{ t('feedback.helpful') }}</button>
      <button class="button small ghost" type="button" data-testid="feedback-wrong" :disabled="state === 'sending'" @click="state = 'commenting'">{{ t('feedback.wrong') }}</button>
    </div>
  </div>
</template>

<style scoped>
.answer-feedback { margin-top: 8px; font-size: 13px; }
.feedback-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.feedback-actions .button { width: auto; }
.feedback-label { color: var(--text-soft); margin-right: 2px; }
.feedback-form { display: grid; gap: 6px; }
.feedback-form label { color: var(--text-soft); }
.feedback-form textarea { width: 100%; min-height: 56px; resize: vertical; font: inherit; }
.feedback-done { margin: 0; color: var(--text-soft); }
</style>
