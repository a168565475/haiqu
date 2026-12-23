<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { BoardColumn, BoardRow } from '../types';
import { useStepScroll } from '../use-step-scroll';

/** interval：每隔多久滚一行。实时报工滚得快一些 */
const props = withDefaults(
  defineProps<{ columns: BoardColumn[]; rows: BoardRow[]; interval?: number; empty?: string }>(),
  { interval: 3200, empty: '暂无记录' }
);
const viewport = ref<HTMLElement>();
const bodies = ref<HTMLElement[]>();
const { looping, pauseEvents, reset } = useStepScroll(
  viewport,
  computed(() => bodies.value?.[0]),
  { interval: props.interval, headerHeight: 34 }
);
watch(() => props.rows, reset, { flush: 'post' });

/** 数量列里的“—”“待检”等说明不上色，不良数为 0 也不标红 */
function toned({ key, tone }: BoardColumn, row: BoardRow) {
  const value = String(row[key] ?? '');
  return tone === 'strong' || (/\d/.test(value) && !(tone === 'bad' && value === '0'));
}

const cellClass = (column: BoardColumn, row: BoardRow) => [
  column.tone && toned(column, row) && `board-tone-${column.tone}`,
  column.align === 'right' && 'is-right'
];
</script>

<template>
  <div
    ref="viewport"
    class="board-scroll"
    tabindex="0"
    aria-label="数据表格，可滚动；停留时暂停轮播"
    v-on="pauseEvents"
  >
    <table class="board-table">
      <colgroup>
        <col v-for="column in columns" :key="column.key" :style="{ width: column.width }" />
      </colgroup>
      <thead>
        <tr>
          <th v-for="column in columns" :key="column.key" scope="col" :class="{ 'is-right': column.align === 'right' }">
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <tbody
        v-for="copy in looping ? 2 : 1"
        :key="copy"
        ref="bodies"
        :aria-hidden="copy === 2 || undefined"
        :inert="copy === 2"
      >
        <tr v-for="(row, index) in rows" :key="index">
          <td
            v-for="column in columns"
            :key="column.key"
            :class="cellClass(column, row)"
            :title="String(row[column.key] ?? '—')"
          >
            {{ row[column.key] ?? '—' }}
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="!rows.length" class="board-empty">{{ empty }}</p>
  </div>
</template>
