<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import SectionState from '../../components/section-state.vue';
import { useTodo } from '../use-todo';

/** 等着审核的打样申请和工价方案 */
const props = defineProps<{ refreshKey: string }>();
const { sampleState, wageState, samples, wages, sampleChecked, sampleHasMore, wageTotal, loading, reload } = useTodo(
  () => props.refreshKey
);

const sampleRows = computed(() =>
  samples.value.map(row => ({
    id: row.id,
    to: `/samples/${encodeURIComponent(row.id)}/director-review`,
    number: row.request_number,
    text: row.item_summary.text || row.customer_name,
    note: `期望完成 ${row.sample_due_date || row.requested_due_at?.slice(0, 10) || '未填写'}`
  }))
);
const wageRows = computed(() =>
  wages.value.map(row => ({
    id: row.id,
    to: `/workshop/wage-schemes/${encodeURIComponent(row.id)}`,
    number: row.scheme_number,
    text: `${row.product.name} · ${row.workshop.name}`,
    note: row.production_task.task_number
  }))
);
const sampleNote = computed(() => {
  const more = sampleHasMore.value ? '；其余请到列表查看' : '';
  return `已核对前 ${sampleChecked.value} 条，仅列出你可确认的申请${more}。`;
});
const groups = computed(() => [
  {
    key: 'samples',
    title: '打样待确认',
    scope: '本页可确认',
    state: sampleState.value,
    count: `${samples.value.length} 项`,
    rows: sampleRows.value,
    loading: '正在核对待确认申请…',
    forbidden: '暂无查看或确认打样申请的权限',
    error: '打样申请加载失败',
    empty: sampleChecked.value || sampleHasMore.value ? '本页暂无你可确认的申请' : '暂无待确认打样申请',
    note: sampleNote.value,
    more: { to: '/samples?status=DIRECTOR_REVIEW', text: '查看待确认申请' }
  },
  {
    key: 'wages',
    title: '工价待审批',
    scope: '可查看范围',
    state: wageState.value,
    count: `${wageTotal.value} 份`,
    rows: wageRows.value,
    loading: '正在读取待审批工价…',
    forbidden: '暂无工价方案查看权限',
    error: '工价方案加载失败',
    empty: '可查看范围内暂无待审批工价',
    note: `${wages.value.length ? `展示前 ${wages.value.length} 份；` : ''}审批权限以单据核验为准。`,
    more: { to: '/workshop/wage-schemes', text: '查看工价方案' }
  }
]);
</script>

<template>
  <PagePanel title="待处理事项" flush data-module="todo" :aria-busy="loading">
    <section
      v-for="group in groups"
      :key="group.key"
      class="todo-group"
      :aria-label="group.title"
      :data-state="group.state"
      :data-testid="`todo-${group.key}`"
    >
      <header class="flex items-baseline gap-8px px-16px pt-10px">
        <h3 class="font-600">{{ group.title }}</h3>
        <span class="text-12px text-secondary">{{ group.scope }}</span>
        <strong class="font-600">{{ group.state === 'ready' ? group.count : '—' }}</strong>
        <RouterLink v-if="group.state !== 'forbidden'" class="ml-auto text-primary" :to="group.more.to">
          {{ group.more.text }}
        </RouterLink>
      </header>
      <SectionState v-if="group.state === 'loading'" loading :text="group.loading" />
      <SectionState v-else-if="group.state === 'forbidden'" :text="group.forbidden" />
      <SectionState v-else-if="group.state === 'error'" :error="group.error" @retry="reload" />
      <template v-else>
        <SectionState v-if="!group.rows.length" :text="group.empty" />
        <RouterLink v-for="row in group.rows" :key="row.id" class="todo-row" :to="row.to">
          <strong class="shrink-0 text-primary font-500">{{ row.number }}</strong>
          <span class="min-w-0 truncate" :title="row.text">{{ row.text }}</span>
          <small class="ml-auto shrink-0 text-12px text-secondary">{{ row.note }}</small>
        </RouterLink>
        <p class="note px-16px pb-10px pt-4px text-12px text-secondary">{{ group.note }}</p>
      </template>
    </section>
  </PagePanel>
</template>

<style scoped lang="scss">
.todo-group + .todo-group {
  border-top: 1px solid var(--erp-color-border);
}

.todo-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
  padding: 7px 16px;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }
}
</style>
