<script setup lang="ts">
import { nextTick, useTemplateRef, watch } from 'vue';
import type { WorkJournal } from '@/types/workJournals';
import { shanghaiTime } from '@/views/attendance/attendancePresentation';
import { preview, timestamp } from '../journal-text';

/** 左侧提交记录，方向键上下可连着看 */
const props = defineProps<{ rows: WorkJournal[]; currentId: string; pattern: RegExp | null }>();
const emit = defineEmits<{ choose: [position: number] }>();
const list = useTemplateRef<HTMLElement>('list');

const currentRow = () => list.value?.querySelector<HTMLButtonElement>('[aria-current="true"]');

async function move(position: number) {
  emit('choose', position);
  await nextTick();
  currentRow()?.focus({ preventScroll: true });
}

watch(
  () => [props.currentId, props.rows],
  () => currentRow()?.scrollIntoView?.({ block: 'nearest' }),
  { flush: 'post' }
);
</script>

<template>
  <section class="journal-index" aria-label="提交记录">
    <p class="px-16px py-10px text-secondary">共 {{ rows.length }} 篇</p>
    <div ref="list" class="min-h-0 flex-1 overflow-auto">
      <button
        v-for="(row, position) in rows"
        :key="row.id"
        type="button"
        class="record"
        :aria-current="currentId === row.id"
        @click="emit('choose', position)"
        @keydown.down.prevent="move(position + 1)"
        @keydown.up.prevent="move(position - 1)"
      >
        <span class="flex items-baseline gap-8px">
          <strong class="min-w-0 truncate font-600" :title="row.author">{{ row.author }}</strong>
          <span class="min-w-0 flex-1 truncate text-12px text-secondary" :title="row.departments.join(' / ')">
            {{ row.departments.join(' / ') }}
          </span>
          <time class="text-12px text-secondary" :datetime="timestamp(row.submitted_at)">
            {{ shanghaiTime(timestamp(row.submitted_at)).slice(0, 5) }}
          </time>
        </span>
        <span class="truncate" :title="row.template">{{ row.template }}</span>
        <span class="preview truncate text-12px text-secondary">{{ preview(row, pattern) }}</span>
      </button>
    </div>
  </section>
</template>

<style scoped lang="scss">
.journal-index {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--erp-color-border);
}

.record {
  display: grid;
  gap: 2px;
  width: 100%;
  padding: 10px 16px;
  border-top: 1px solid var(--erp-color-border);
  background: transparent;
  grid-template-columns: minmax(0, 1fr);
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &[aria-current='true'] {
    background: var(--erp-color-selected);

    strong {
      color: var(--erp-color-selected-text);
    }
  }
}
</style>
