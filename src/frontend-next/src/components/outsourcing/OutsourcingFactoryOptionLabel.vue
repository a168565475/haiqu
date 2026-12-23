<script setup lang="ts">
import { computed } from 'vue'
import type { TubeFactory } from '@/types/tubeOutsourcing'

const props = defineProps<{ factory: TubeFactory }>()
const label = computed(() => {
  const remark = props.factory.remark?.trim()
  return remark ? `${props.factory.name}（${remark}）` : props.factory.name
})
</script>

<template>
  <span class="factory-option-label" :title="label">{{ label }}</span>
</template>

<style scoped>
.factory-option-label { display: block; max-width: min(360px, 65vw); overflow: hidden; text-overflow: ellipsis; }
</style>
