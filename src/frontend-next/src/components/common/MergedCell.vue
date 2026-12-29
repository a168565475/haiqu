<script setup lang="ts">
import type { CellSpan } from '@/utils/mergedCells';
import RightBrace from './RightBrace.vue';

/** 表格里的一格：和上下几行内容一样时合成一格，左边画右括号 */
defineProps<{ span?: CellSpan }>();
</script>

<template>
  <td
    v-if="!span || span.size"
    :rowspan="span && span.size > 1 ? span.size : undefined"
    :class="{ 'is-merged': span && span.size > 1, 'has-brace': span?.brace }"
  >
    <RightBrace v-if="span?.brace" />
    <slot />
  </td>
</template>

<style scoped>
td.is-merged {
  position: relative;
}
td.has-brace.is-merged {
  padding-left: 18px;
}
</style>
