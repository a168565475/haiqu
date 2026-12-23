<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import LineColumn from './line-column.vue';

/** 只读列：过长时省略，悬停看全文 */
defineProps<{
  label: string;
  value: (line: BomLineInput) => string | number | null | undefined;
  width?: number;
  minWidth?: number;
  align?: 'left' | 'right';
}>();
</script>

<template>
  <LineColumn :label="label" :width="width" :min-width="minWidth" :align="align" show-overflow-tooltip>
    <template #default="{ row }">{{ value(row) || '—' }}</template>
  </LineColumn>
</template>
