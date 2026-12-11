<script setup lang="ts">
defineProps<{
  title: string
  text?: string
  steps?: string[]
}>()
</script>

<template>
  <div class="empty-state" data-testid="empty-state">
    <strong class="empty-title">{{ title }}</strong>
    <p v-if="text" class="empty-text">{{ text }}</p>
    <ol v-if="steps?.length" class="empty-steps">
      <li v-for="(step, index) in steps" :key="index">{{ step }}</li>
    </ol>
    <div v-if="$slots.default" class="empty-actions"><slot /></div>
  </div>
</template>

<style scoped>
.empty-state {
  display: grid;
  justify-items: center;
  gap: 10px;
  padding: 28px 16px;
  text-align: center;
  color: var(--text-soft);
  border: 1px dashed var(--border);
  border-radius: var(--radius-lg);
}
.empty-title { color: var(--text); font-size: 18px; }
.empty-text { margin: 0; max-width: 560px; }
.empty-steps { margin: 0; padding-left: 20px; display: grid; gap: 4px; text-align: left; max-width: 520px; }
.empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin-top: 4px; }
.empty-actions :deep(.button) { width: auto; }
</style>
