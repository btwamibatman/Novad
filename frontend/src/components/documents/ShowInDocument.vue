<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { useViewerStore } from '@/stores/viewer'

const props = defineProps<{
  documentId: number | null | undefined
  page?: number | null
  quote?: string | null
  name?: string | null
}>()

const { t } = useI18n()
const viewer = useViewerStore()

function open(): void {
  if (!props.documentId) return
  viewer.open({ documentId: props.documentId, page: props.page, quote: props.quote, name: props.name })
}
</script>

<template>
  <button v-if="documentId" class="show-in-document" type="button" @click="open">
    {{ page ? t('viewer.show_page', { page }) : t('viewer.show') }}
  </button>
</template>

<style scoped>
.show-in-document {
  display: inline;
  margin-left: 6px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent);
  font: inherit;
  font-size: 13px;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
}
.show-in-document:hover { color: var(--accent-2); }
.show-in-document:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }
</style>
