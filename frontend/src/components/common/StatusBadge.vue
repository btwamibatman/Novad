<script setup lang="ts">
import type { StatusTone } from '@/utils/status'

withDefaults(defineProps<{ tone?: StatusTone }>(), { tone: 'neutral' })
</script>

<template>
  <span class="badge" :class="`tone-${tone}`"><slot /></span>
</template>
