<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useDocumentsStore } from '@/stores/documents'
import type { DocumentRead } from '@/types/document'

const MAX_TAGS = 12

const props = defineProps<{ document: DocumentRead }>()

const { t } = useI18n()
const documentsStore = useDocumentsStore()
const { handle } = useApiErrorHandler()

const renaming = ref(false)
const nameDraft = ref('')
const tagDraft = ref('')
const nameInput = ref<HTMLInputElement | null>(null)
const tags = computed(() => props.document.tags ?? [])
const suggestions = computed(() =>
  documentsStore.allTags.filter((tag) => !tags.value.some((own) => own.toLocaleLowerCase() === tag.toLocaleLowerCase())),
)
const saving = computed(() => documentsStore.isPending('update', props.document.id))

watch(
  () => props.document.id,
  () => {
    renaming.value = false
    tagDraft.value = ''
  },
)

async function startRename(): Promise<void> {
  nameDraft.value = props.document.filename
  renaming.value = true
  await nextTick()
  nameInput.value?.select()
}

async function saveName(): Promise<void> {
  const name = nameDraft.value.trim()
  if (!name || name === props.document.filename) {
    renaming.value = false
    return
  }
  try {
    await documentsStore.update(props.document.id, { filename: name })
    renaming.value = false
  } catch (error) {
    handle(error)
  }
}

async function saveTags(next: string[]): Promise<void> {
  try {
    await documentsStore.update(props.document.id, { tags: next })
  } catch (error) {
    handle(error)
  }
}

async function addTag(): Promise<void> {
  const value = tagDraft.value.trim().replace(/^#/, '')
  if (!value) return
  if (tags.value.some((tag) => tag.toLocaleLowerCase() === value.toLocaleLowerCase())) {
    tagDraft.value = ''
    return
  }
  await saveTags([...tags.value, value])
  tagDraft.value = ''
}

function removeTag(tag: string): void {
  void saveTags(tags.value.filter((value) => value !== tag))
}
</script>

<template>
  <div class="meta-editor">
    <div class="meta-row">
      <span class="detail-label">{{ t('meta.name') }}</span>
      <form v-if="renaming" class="rename-form" @submit.prevent="saveName" @keydown.esc.stop.prevent="renaming = false">
        <input ref="nameInput" v-model="nameDraft" class="field" maxlength="255" :aria-label="t('meta.name')" :disabled="saving" />
        <button class="button small primary" type="submit" :disabled="saving || !nameDraft.trim()">{{ t('meta.save') }}</button>
        <button class="button small" type="button" @click="renaming = false">{{ t('common.cancel') }}</button>
      </form>
      <span v-else class="name-view">
        <span class="name-text">{{ document.filename }}</span>
        <button class="button small ghost" type="button" data-testid="rename" @click="startRename">{{ t('meta.rename') }}</button>
      </span>
    </div>
    <div class="meta-row">
      <span class="detail-label">{{ t('meta.type') }}</span>
      <span>{{ t(`doc_type.${document.doc_type ?? 'unknown'}`) }}</span>
    </div>
    <div class="meta-row stacked">
      <span class="detail-label">{{ t('meta.tags') }}</span>
      <ul v-if="tags.length" class="tag-list">
        <li v-for="tag in tags" :key="tag" class="tag-chip">
          <span>{{ tag }}</span>
          <button type="button" :disabled="saving" :aria-label="t('meta.remove_tag', { tag })" @click="removeTag(tag)">×</button>
        </li>
      </ul>
      <form v-if="tags.length < MAX_TAGS" class="tag-form" @submit.prevent="addTag">
        <input
          v-model="tagDraft"
          class="field"
          maxlength="40"
          :list="`tag-suggestions-${document.id}`"
          :placeholder="t('meta.tag_placeholder')"
          :aria-label="t('meta.add_tag')"
          :disabled="saving"
        />
        <datalist :id="`tag-suggestions-${document.id}`">
          <option v-for="tag in suggestions" :key="tag" :value="tag" />
        </datalist>
        <button class="button small" type="submit" :disabled="saving || !tagDraft.trim()">{{ t('meta.add_tag') }}</button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.meta-editor { display: grid; gap: 12px; margin-bottom: 16px; padding-bottom: 16px; border-bottom: 1px solid var(--border-soft); }
.meta-row { display: grid; grid-template-columns: 110px minmax(0, 1fr); align-items: center; gap: 8px; }
.meta-row.stacked { grid-template-columns: 1fr; }
.name-view { display: flex; align-items: center; gap: 8px; min-width: 0; }
.name-text { overflow-wrap: anywhere; min-width: 0; }
.rename-form, .tag-form { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.rename-form .field, .tag-form .field { flex: 1 1 140px; min-width: 0; height: 34px; }
.rename-form .button, .tag-form .button, .name-view .button { width: auto; }
.tag-list { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
.tag-chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 4px 2px 10px; border-radius: 999px; background: var(--accent-soft); color: var(--text); font-size: 13px; }
.tag-chip button { border: 0; background: none; color: var(--text-soft); cursor: pointer; font-size: 15px; line-height: 1; padding: 0 4px; }
.tag-chip button:hover { color: var(--danger); }
</style>
