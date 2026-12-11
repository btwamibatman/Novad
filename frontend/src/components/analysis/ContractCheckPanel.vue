<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import ShowInDocument from '@/components/documents/ShowInDocument.vue'

import { documentsApi } from '@/api/documents'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useDocumentsStore } from '@/stores/documents'
import type { ContractReview, ReviewFinding } from '@/types/document'

const { t } = useI18n()
const documentsStore = useDocumentsStore()
const { handle } = useApiErrorHandler()
const document = computed(() => documentsStore.selectedDocument)
const review = ref<ContractReview | null>(null)
const loading = ref(false)
const failed = ref(false)

async function load(): Promise<void> {
  review.value = null
  failed.value = false
  if (!document.value || document.value.status !== 'processed') return
  const id = document.value.id
  loading.value = true
  try {
    const result = await documentsApi.checkContract(id)
    if (document.value?.id === id) review.value = result
  } catch (error) {
    failed.value = true
    handle(error)
  } finally {
    loading.value = false
  }
}

watch(() => [document.value?.id, document.value?.status], load, { immediate: true })

const counts = computed(() => {
  const findings = review.value?.findings ?? []
  return {
    high: findings.filter((f) => f.severity === 'high').length,
    medium: findings.filter((f) => f.severity === 'medium').length,
    low: findings.filter((f) => f.severity === 'low').length,
  }
})

function message(finding: ReviewFinding): string {
  const params = { ...finding.params }
  if (finding.code === 'missing_section' && params.section) {
    params.section = t(`contract_check.section.${params.section}`)
  }
  if (finding.code === 'invalid_identifier' && params.reason) {
    params.reason = t(`contract_check.reason.${params.reason}`)
  }
  return t(`contract_check.code.${finding.code}`, params)
}
</script>

<template>
  <article class="panel">
    <div class="panel-head">
      <h2 class="panel-title">{{ t('contract_check.title') }}</h2>
      <span v-if="review" class="muted">
        {{ t('contract_check.summary', counts) }}
      </span>
    </div>
    <div class="panel-body">
      <p class="section-help">{{ t('contract_check.notice') }}</p>
      <p v-if="!document || document.status !== 'processed'" class="muted">
        {{ t('contract_check.not_processed') }}
      </p>
      <p v-else-if="loading" class="muted" aria-live="polite">{{ t('contract_check.loading') }}</p>
      <p v-else-if="failed" class="muted">{{ t('common.error') }}</p>
      <template v-else-if="review">
        <p v-if="review.kind !== 'contract'" class="muted">{{ t(`contract_check.kind.${review.kind}`) }}</p>
        <p v-if="!review.findings.length" class="check-ok">{{ t('contract_check.none') }}</p>
        <ul v-else class="findings">
          <li v-for="(finding, index) in review.findings" :key="index" :class="['finding', finding.severity]">
            <span class="severity">{{ t(`contract_check.severity.${finding.severity}`) }}</span>
            <div>
              <p class="finding-text">{{ message(finding) }}</p>
              <blockquote v-if="finding.quote">
                «{{ finding.quote }}»
                <small v-if="finding.page">{{ t('contract_check.page', { page: finding.page }) }}</small>
                <ShowInDocument :document-id="document?.id" :page="finding.page" :quote="finding.quote" :name="document?.filename" />
              </blockquote>
            </div>
          </li>
        </ul>
        <p class="muted checks">{{ t('contract_check.checked', { checks: review.checks.map((c) => t(`contract_check.check.${c}`)).join(', ') }) }}</p>
      </template>
    </div>
  </article>
</template>

<style scoped>
.findings { list-style: none; margin: 12px 0; padding: 0; display: grid; gap: 10px; }
.finding { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 12px; padding: 10px 12px; border: 1px solid var(--border, #ddd); border-radius: 8px; border-left-width: 4px; }
.finding.high { border-left-color: #c62828; }
.finding.medium { border-left-color: #ef8f00; }
.finding.low { border-left-color: #8a8a8a; }
.severity { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
.finding-text { margin: 0 0 4px; }
blockquote { margin: 0; color: var(--text-soft); font-size: 13px; overflow-wrap: anywhere; }
blockquote small { margin-left: 6px; }
.check-ok { margin: 12px 0; }
.checks { font-size: 12px; }
</style>
