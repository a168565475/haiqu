<script setup lang="ts">
import { formatDate, formatDateTime } from '@/utils/format';

/** 单据最下面的签批栏：一格一个人，签了的写怎么说、什么时候，正轮到的亮着 */
export interface Signature {
  title: string;
  who: string;
  state: 'done' | 'rejected' | 'now' | 'later';
  /** 同意、退回、等审批…… */
  said: string;
  at?: string | null;
}
defineProps<{ rows: Signature[] }>();
/** 今年的不写年份，一行写得下 */
const time = (at: string) => {
  const text = at.length > 10 ? formatDateTime(at) : formatDate(at);
  return text.startsWith(String(new Date().getFullYear())) ? text.slice(5) : text;
};
</script>

<template>
  <ol class="signs" aria-label="签批">
    <li
      v-for="(row, index) in rows"
      :key="index"
      :class="`is-${row.state}`"
      :aria-current="row.state === 'now' ? 'step' : undefined"
    >
      <span class="title">{{ row.title }}</span>
      <strong>{{ row.who || '—' }}</strong>
      <span class="said">{{ row.said }}</span>
      <time v-if="row.at">{{ time(row.at) }}</time>
    </li>
  </ol>
</template>

<style scoped lang="scss">
.signs {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  grid-column: 1 / -1;
}

li {
  display: grid;
  min-height: 96px;
  align-content: start;
  padding: 8px 10px;
  border: solid var(--line);
  border-width: 0 1px 1px 0;
}

.title,
time {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

strong {
  margin-top: 2px;
  font-size: 15px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

time {
  font-variant-numeric: tabular-nums;
}

.is-done .said {
  color: var(--erp-color-success);
}

.is-rejected .said {
  color: var(--erp-color-danger);
}

.is-now {
  background: var(--erp-color-selected);
}

.is-later strong {
  color: var(--erp-color-text-muted);
  font-weight: 400;
}
</style>
