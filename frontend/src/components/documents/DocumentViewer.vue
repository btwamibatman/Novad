<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { documentsApi } from '@/api/documents'
import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useDocumentsStore } from '@/stores/documents'
import { useViewerStore } from '@/stores/viewer'
import type { DocumentPages } from '@/types/document'
import { highlightQuote } from '@/utils/quote'

const { t } = useI18n()
const viewer = useViewerStore()
const documentsStore = useDocumentsStore()
const { handle } = useApiErrorHandler()

const pages = ref<DocumentPages | null>(null)
const page = ref(1)
const rects = ref<number[][]>([])
const rectsPage = ref<number | null>(null)
const locating = ref(false)
const matched = ref<boolean | null>(null)
const loadFailed = ref(false)
const imageLoading = ref(true)
const dialog = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null

const target = computed(() => viewer.target)
const documentName = computed(() => {
  const value = target.value
  if (!value) return ''
  return value.name || documentsStore.documents.find((doc) => doc.id === value.documentId)?.filename || `#${value.documentId}`
})
const pageCount = computed(() => pages.value?.page_count ?? 0)
const imageUrl = computed(() => (target.value ? documentsApi.pageImageUrl(target.value.documentId, page.value) : ''))
const pageText = computed(() => pages.value?.pages.find((item) => item.page === page.value)?.text ?? '')
const highlighted = computed(() => highlightQuote(pageText.value, target.value?.quote))
const visibleRects = computed(() => (rectsPage.value === page.value ? rects.value : []))
const status = computed(() => {
  if (!target.value?.quote) return ''
  if (locating.value) return t('viewer.locating')
  if (visibleRects.value.length) return t('viewer.quote_found')
  if (highlighted.value.found) return t('viewer.quote_text_only')
  if (matched.value === false) return t('viewer.quote_not_found')
  return ''
})

async function load(): Promise<void> {
  const value = target.value
  pages.value = null
  rects.value = []
  rectsPage.value = null
  matched.value = null
  loadFailed.value = false
  if (!value) return
  page.value = value.page && value.page > 0 ? value.page : 1
  imageLoading.value = true
  const id = value.documentId
  const revision = viewer.revision
  try {
    const info = await documentsApi.pages(id)
    if (viewer.revision !== revision) return
    pages.value = info
    if (page.value > info.page_count) page.value = 1
  } catch (error) {
    if (viewer.revision === revision) loadFailed.value = true
    handle(error)
    return
  }
  if (!value.quote) return
  locating.value = true
  try {
    const location = await documentsApi.locate(id, value.quote, value.page ?? null)
    if (viewer.revision !== revision) return
    matched.value = location.matched
    if (location.matched && location.page) {
      page.value = location.page
      rects.value = location.rects
      rectsPage.value = location.page
    }
  } catch (error) {
    handle(error)
  } finally {
    if (viewer.revision === revision) locating.value = false
  }
}

function go(delta: number): void {
  const next = page.value + delta
  if (next < 1 || next > pageCount.value) return
  page.value = next
}

function close(): void {
  viewer.close()
}

function onKeydown(event: KeyboardEvent): void {
  if (!viewer.isOpen) return
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
  } else if (event.key === 'ArrowRight' && !(event.target instanceof HTMLInputElement)) {
    go(1)
  } else if (event.key === 'ArrowLeft' && !(event.target instanceof HTMLInputElement)) {
    go(-1)
  }
}

watch(page, () => {
  imageLoading.value = true
})

watch(
  () => viewer.revision,
  async () => {
    if (!viewer.isOpen) return
    if (!previousFocus) previousFocus = document.activeElement as HTMLElement | null
    window.addEventListener('keydown', onKeydown)
    void load()
    await nextTick()
    dialog.value?.focus()
  },
)

watch(
  () => viewer.isOpen,
  (open) => {
    if (open) return
    window.removeEventListener('keydown', onKeydown)
    previousFocus?.focus?.()
    previousFocus = null
  },
)

onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div v-if="target" class="viewer-backdrop" @click.self="close">
    <section
      ref="dialog"
      class="viewer"
      role="dialog"
      aria-modal="true"
      aria-labelledby="viewer-title"
      tabindex="-1"
    >
      <header class="viewer-head">
        <h2 id="viewer-title" :title="documentName">{{ documentName }}</h2>
        <div class="viewer-nav">
          <button class="button" type="button" :disabled="page <= 1" :aria-label="t('viewer.prev')" @click="go(-1)">‹</button>
          <span aria-live="polite">{{ pageCount ? t('viewer.page_of', { page, total: pageCount }) : '…' }}</span>
          <button class="button" type="button" :disabled="page >= pageCount" :aria-label="t('viewer.next')" @click="go(1)">›</button>
        </div>
        <a class="button ghost" :href="documentsApi.downloadUrl(target.documentId)" download>{{ t('viewer.download') }}</a>
        <button class="button" type="button" @click="close">{{ t('viewer.close') }}</button>
      </header>
      <p v-if="status" class="viewer-status" :class="{ warn: matched === false && !highlighted.found }" aria-live="polite">{{ status }}</p>
      <p v-if="loadFailed" class="viewer-status warn">{{ t('viewer.load_failed') }}</p>
      <div v-else class="viewer-body">
        <div class="viewer-page">
          <div class="page-frame">
            <img
              :key="imageUrl"
              :src="imageUrl"
              :alt="t('viewer.page_image', { page })"
              @load="imageLoading = false"
              @error="imageLoading = false"
            />
            <span
              v-for="(rect, index) in visibleRects"
              :key="index"
              class="highlight"
              data-testid="viewer-highlight"
              :style="{
                left: `${rect[0]! * 100}%`,
                top: `${rect[1]! * 100}%`,
                width: `${(rect[2]! - rect[0]!) * 100}%`,
                height: `${(rect[3]! - rect[1]!) * 100}%`,
              }"
            />
            <span v-if="imageLoading" class="page-loading">{{ t('viewer.loading') }}</span>
          </div>
        </div>
        <aside class="viewer-text" :aria-label="t('viewer.page_text')">
          <h3>{{ t('viewer.page_text') }}</h3>
          <p v-if="!pageText" class="muted">{{ t('viewer.no_text') }}</p>
          <p v-else class="page-text"><template v-for="(part, index) in highlighted.parts" :key="index"><mark v-if="part.mark">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></p>
        </aside>
      </div>
    </section>
  </div>
</template>

<style scoped>
.viewer-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: var(--space-4);
  background: rgba(8, 10, 14, 0.62);
}
.viewer {
  display: flex;
  flex-direction: column;
  width: min(1200px, 100%);
  height: min(92vh, 1000px);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow);
  outline: none;
  overflow: hidden;
}
.viewer-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-bottom: 1px solid var(--border-soft);
}
.viewer-head h2 {
  flex: 1 1 200px;
  min-width: 0;
  margin: 0;
  font-size: 16px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.viewer-nav { display: flex; align-items: center; gap: var(--space-2); white-space: nowrap; }
.viewer-head .button { width: auto; min-width: 0; }
.viewer-status {
  margin: 0;
  padding: var(--space-2) var(--space-4);
  font-size: var(--font-size-small);
  background: var(--accent-soft);
}
.viewer-status.warn { background: var(--warning-soft); }
.viewer-body {
  display: grid;
  grid-template-columns: minmax(0, 3fr) minmax(240px, 2fr);
  flex: 1;
  min-height: 0;
}
.viewer-page { overflow: auto; padding: var(--space-4); background: var(--surface-2); }
.page-frame { position: relative; width: 100%; max-width: 820px; margin: 0 auto; }
.page-frame img { display: block; width: 100%; height: auto; background: #fff; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.18); }
.highlight {
  position: absolute;
  background: rgba(255, 213, 0, 0.38);
  outline: 2px solid rgba(230, 170, 0, 0.9);
  border-radius: 2px;
  pointer-events: none;
}
.page-loading { position: absolute; top: var(--space-3); left: var(--space-3); font-size: var(--font-size-small); color: #333; }
.viewer-text { overflow: auto; padding: var(--space-4); border-left: 1px solid var(--border-soft); }
.viewer-text h3 { margin: 0 0 var(--space-2); font-size: 14px; }
.page-text { white-space: pre-wrap; font-size: 13px; line-height: 1.5; overflow-wrap: anywhere; }
.page-text mark { background: rgba(255, 213, 0, 0.45); color: inherit; border-radius: 2px; }
.muted { color: var(--muted); }
@media (max-width: 760px) {
  .viewer-backdrop { padding: 0; }
  .viewer { height: 100vh; height: 100dvh; border-radius: 0; }
  .viewer-head { gap: var(--space-2); padding: var(--space-2) var(--space-3); }
  .viewer-head h2 { flex-basis: 100%; }
  .viewer-nav { margin-right: auto; }
  .viewer-body { grid-template-columns: 1fr; grid-template-rows: minmax(0, 3fr) minmax(0, 2fr); }
  .viewer-text { border-left: 0; border-top: 1px solid var(--border-soft); }
}
</style>
