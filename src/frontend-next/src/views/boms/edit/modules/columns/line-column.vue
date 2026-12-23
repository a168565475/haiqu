<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';

/** 用料表的一列，插槽里的 row 直接是用料行；其余属性原样交给 ElTableColumn */
defineProps<{
  label: string;
  width?: number;
  minWidth?: number;
  align?: 'left' | 'center' | 'right';
  fixed?: 'left' | 'right';
  showOverflowTooltip?: boolean;
}>();
defineSlots<{ default: (props: { row: BomLineInput; index: number }) => unknown }>();

const asLine = (row: unknown) => row as BomLineInput;
</script>

<template>
  <ElTableColumn
    :label="label"
    :width="width"
    :min-width="minWidth"
    :align="align"
    :fixed="fixed"
    :show-overflow-tooltip="showOverflowTooltip"
  >
    <template #default="{ row, $index }">
      <!-- 表格建列时会用空行试渲染一次（序号为 -1） -->
      <slot v-if="$index >= 0" :row="asLine(row)" :index="$index" />
    </template>
  </ElTableColumn>
</template>
