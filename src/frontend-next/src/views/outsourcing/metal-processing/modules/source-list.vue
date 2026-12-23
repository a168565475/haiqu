<script setup lang="ts">
import ListSearch from '@/components/list/list-search.vue';
import type { P4Source } from '@/types/metalProcessingP4';

defineProps<{ rows: P4Source[]; loading: boolean; selectedId?: string }>();
const emit = defineEmits<{ select: [row: P4Source] }>();
const search = defineModel<string>('search', { required: true });
const status = defineModel<string>('status', { required: true });
</script>

<template>
  <aside class="min-h-0 flex-col border-1 border-line rounded-8px border-solid bg-surface" aria-label="金工来源">
    <header class="flex-col shrink-0 gap-8px border-b-1 border-line border-solid p-12px">
      <div class="flex-y-center justify-between">
        <h2 class="text-15px font-600">金工来源</h2>
        <span class="text-secondary">{{ rows.length }} 条</span>
      </div>
      <ListSearch v-model="search" label="搜索领料单、部位或身份" placeholder="搜索领料单、部位、身份" />
      <ElSelect v-model="status" aria-label="来源状态">
        <ElOption label="全部来源（含历史）" value="ALL" />
        <ElOption label="进行中" value="OPEN" />
        <ElOption label="已结清" value="CLOSED" />
      </ElSelect>
    </header>
    <div v-loading="loading" class="min-h-120px flex-1 overflow-auto">
      <button
        v-for="row in rows"
        :key="row.issue_line_id"
        type="button"
        class="source-item"
        :class="{ 'is-selected': row.issue_line_id === selectedId }"
        :aria-pressed="row.issue_line_id === selectedId"
        :title="row.component_identity"
        @click="emit('select', row)"
      >
        <span class="flex justify-between gap-8px">
          <strong class="truncate font-500">{{ row.part_name || '未命名部位' }}</strong>
          <span class="shrink-0 text-12px text-secondary">{{ row.status === 'CLOSED' ? '已结清' : '进行中' }}</span>
        </span>
        <span class="flex justify-between gap-8px text-12px text-secondary">
          <span class="truncate">{{ row.issue_number }}</span>
          <span class="shrink-0">{{ row.completed_pieces ?? '—' }}/{{ row.issued_pieces ?? '—' }} 支完成</span>
        </span>
      </button>
      <p v-if="!rows.length && !loading" class="px-16px py-40px text-center text-secondary">
        暂无已出库金工管材来源，请先完成领料出库
      </p>
    </div>
  </aside>
</template>

<style scoped lang="scss">
.source-item {
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--erp-color-border);
  color: var(--erp-color-text-primary);
  background: transparent;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-selected {
    background: var(--erp-color-selected);
  }

  &:focus-visible {
    outline-offset: -2px;
  }
}
</style>
