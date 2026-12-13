<script setup lang="ts">
import { computed } from 'vue'
import type { ColorCount } from '@/utils/fabricPlanGroups'

const props = defineProps<{ colors: ColorCount[]; label: string; unit: string }>()
const details = computed(() => props.colors.map(item =>
  `${item.label} ${item.quantity.toLocaleString('zh-CN')} ${props.unit}` +
  (item.fabrics.size ? ' · 布料 ' + [...item.fabrics].join('、') : '')))
</script>

<template>
  <ElTooltip placement="top" :show-after="100">
    <template #content><div v-for="line in details" :key="line">{{ line }}</div></template>
    <span class="plan-colors" tabindex="0" :aria-label="label + '，' + details.join('，')">
      <span>{{ colors[0]?.label }}</span><b v-if="colors.length > 1">+{{ colors.length - 1 }}</b>
    </span>
  </ElTooltip>
</template>

<style scoped>
.plan-colors { display: inline-flex; max-width: 100%; align-items: center; gap: 4px; vertical-align: middle; cursor: help; }
.plan-colors > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.plan-colors b { flex: none; color: var(--el-color-primary); }
</style>
