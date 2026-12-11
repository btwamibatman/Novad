<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useApiErrorHandler } from '@/composables/useApiErrorHandler'
import { useToasts } from '@/composables/useToasts'
import { useDocumentsStore } from '@/stores/documents'

const { t } = useI18n()
const emit = defineEmits<{ close: []; uploaded: [documentId: number] }>()
const documentsStore = useDocumentsStore()
const { handle } = useApiErrorHandler()
const { show } = useToasts()
const fileInput = ref<HTMLInputElement | null>(null)
const selectedFiles = ref<File[]>([])
const dragover = ref(false)
const fileTrigger = ref<HTMLButtonElement | null>(null)

onMounted(() => fileTrigger.value?.focus())

const ACCEPTED = /\.(pdf|docx)$/

function choose(files: FileList | null | undefined): void {
  const list = Array.from(files ?? [])
  const accepted = list.filter((file) => ACCEPTED.test(file.name.toLocaleLowerCase()))
  if (accepted.length < list.length) show(t('upload.skipped_unsupported', { count: list.length - accepted.length }), 'error')
  selectedFiles.value = accepted
}

function updateFile(event: Event): void {
  choose((event.target as HTMLInputElement).files)
}

function removeFile(index: number): void {
  selectedFiles.value = selectedFiles.value.filter((_, i) => i !== index)
}

async function upload(files: File[]): Promise<void> {
  if (documentsStore.busy) return
  if (!files.length) {
    show(t('upload.choose_pdf'), 'error')
    return
  }
  const result = await documentsStore.uploadMany(files)
  for (const failure of result.failed) handle(failure.error)
  if (result.failed.length) {
    show(t('upload.some_failed', { failed: result.failed.length, total: files.length }), 'error')
    selectedFiles.value = files.filter((file) => result.failed.some((failure) => failure.name === file.name))
    return
  }
  selectedFiles.value = []
  if (fileInput.value) fileInput.value.value = ''
  show(files.length === 1 ? t('upload.completed') : t('upload.completed_many', { count: files.length }), 'success')
  const last = result.uploaded[result.uploaded.length - 1]
  if (last) emit('uploaded', last.id)
  emit('close')
}

function drop(event: DragEvent): void {
  dragover.value = false
  if (!documentsStore.busy) choose(event.dataTransfer?.files)
}
</script>

<template>
  <section class="upload-area" :aria-label="t('upload.title')" @keydown.esc.stop.prevent="emit('close')">
      <form @submit.prevent="upload(selectedFiles)">
        <div
          class="upload-zone"
          :class="{ dragover }"
          @dragover.prevent="dragover = true"
          @dragleave="dragover = false"
          @drop.prevent="drop"
        >
          <div>
            <p class="upload-title">{{ t('upload.add_document') }}</p>
            <p id="upload-help" class="upload-copy">{{ t('upload.help') }}</p>
          </div>
          <input
            ref="fileInput"
            hidden
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            tabindex="-1"
            multiple
            @change="updateFile"
          />
          <div class="upload-file-choice">
            <button ref="fileTrigger" class="button" type="button" :disabled="documentsStore.busy" aria-describedby="upload-help" @click="fileInput?.click()">{{ t('upload.choose_file') }}</button>
            <span class="upload-filename" role="status">{{
              selectedFiles.length === 0
                ? t('upload.no_file')
                : selectedFiles.length === 1
                  ? selectedFiles[0]!.name
                  : t('upload.files_selected', { count: selectedFiles.length })
            }}</span>
          </div>
          <ul v-if="selectedFiles.length > 1" class="upload-list">
            <li v-for="(file, index) in selectedFiles" :key="`${file.name}-${index}`">
              <span>{{ file.name }}</span>
              <button class="link-button" type="button" :disabled="documentsStore.busy" :aria-label="t('upload.remove_file', { name: file.name })" @click="removeFile(index)">×</button>
            </li>
          </ul>
          <div class="upload-actions">
          <button
            class="button primary"
            :class="{ loading: documentsStore.isPending('upload') }"
            type="submit"
            :disabled="documentsStore.busy || !selectedFiles.length"
            :aria-busy="documentsStore.isPending('upload')"
          >
            {{
              documentsStore.isPending('upload')
                ? documentsStore.uploadProgress && documentsStore.uploadProgress.total > 1
                  ? t('upload.uploading_many', documentsStore.uploadProgress)
                  : t('upload.uploading')
                : t('upload.action')
            }}
          </button>
          <button class="button" type="button" @click="emit('close')">{{ t('common.cancel') }}</button>
          </div>
        </div>
      </form>
  </section>
</template>

<style scoped>
.upload-area { margin-bottom: 20px; }
.upload-zone { min-height: 0; padding: 20px; gap: 16px; }
.upload-title { margin-bottom: 6px; font-size: 17px; font-weight: 600; }
.upload-file-choice, .upload-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.upload-filename { color: var(--text-soft); overflow-wrap: anywhere; min-width: 0; }
.upload-list { margin: 0; padding: 0; list-style: none; display: grid; gap: 4px; max-height: 180px; overflow: auto; font-size: 14px; }
.upload-list li { display: flex; justify-content: space-between; gap: 8px; color: var(--text-soft); overflow-wrap: anywhere; }
.link-button { border: 0; background: none; color: var(--text-soft); cursor: pointer; font-size: 16px; line-height: 1; padding: 0 4px; }
.link-button:hover { color: var(--danger); }
</style>
