<script setup lang="ts">
import type { PayableTableRow } from '../payable-display';

/** 规格文字；鼠标停留时列出各项材料属性 */
defineProps<{ row: PayableTableRow }>();
</script>

<template>
  <ElTooltip placement="top" :show-after="80" :disabled="!row.specificationAttributes.length">
    <template #content>
      <div v-for="field in row.specificationAttributes" :key="field.key">{{ field.label }}：{{ field.value }}</div>
    </template>
    <span class="block truncate" tabindex="0">{{ row.displaySpecification }}</span>
  </ElTooltip>
</template>
