<script setup lang="ts">
import type { CuttingDisplayPart } from '@/types/workshopReporting'

withDefaults(defineProps<{
  components?: CuttingDisplayPart[]
  singleLine?: boolean
  label: string
}>(), { components: () => [] })
</script>

<template>
  <ElTooltip v-if="components.length" placement="top-start" effect="light" :show-after="180">
    <template #content>
      <ul class="cutting-group-cell__parts">
        <li v-for="part in components" :key="part.component_identity">
          {{ part.name }}<span v-if="part.source_label">（{{ part.source_label }}）</span> {{ 'quantity_text' in part ? part.quantity_text : `${part.quantity_per_group}${part.unit}` }}
        </li>
      </ul>
      <p class="cutting-group-cell__note">{{ components.some(part => part.source_label || 'quantity_text' in part)
        ? '按对应款色做齐裁片才算 1 套，未标款色的裁片共用。' : '所列裁片全部做齐才算 1 套。' }}</p>
    </template>
    <span class="cutting-group-cell" tabindex="0">
      <span class="cutting-group-cell__name">{{ components[0]?.name || label }}</span>
      <ElTag v-if="components.length > 1" class="cutting-group-cell__count" type="info" size="small" effect="plain">+{{ components.length - 1 }}</ElTag>
    </span>
  </ElTooltip>
  <span v-else :class="{ 'cutting-group-cell__plain': singleLine }" :title="singleLine ? label : undefined">{{ label }}</span>
</template>

<style scoped>
.cutting-group-cell { display: inline-flex; min-width: 0; max-width: 100%; align-items: center; gap: 6px; vertical-align: middle; }
.cutting-group-cell__name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cutting-group-cell__plain { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cutting-group-cell__count { flex: none; }
.cutting-group-cell__parts {
  max-width: 75vw;
  max-height: 50vh;
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}
.cutting-group-cell__parts li { line-height: 22px; white-space: nowrap; }
.cutting-group-cell__note { margin: 6px 0 0; color: var(--erp-color-text-secondary); }
</style>
