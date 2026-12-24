<script setup lang="ts">
import { computed, ref } from 'vue';
import { getWarehouseActivity } from '@/api/warehouseWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import PagePanel from '@/components/page/page-panel.vue';
import type { WarehouseDrill, WarehousePeriod } from '@/types/warehouseWorkbench';
import { queueLabels, warehouseQueues } from '@/views/workbench/WarehouseWorkbenchDisplay';
import OptionSwitch from '../../components/option-switch.vue';
import SectionState from '../../components/section-state.vue';
import { useRequest } from '../../components/use-request';
import { periodOptions } from '../../components/workbench-text';

/** 本期已经办了多少笔收发 */
const emit = defineEmits<{ select: [view: WarehouseDrill] }>();
const period = ref<WarehousePeriod>('month');
const {
  data: result,
  error,
  retry,
  refresh
} = useRequest(
  [period],
  async signal => (await getWarehouseActivity(period.value, 'all', 1, signal, true)).data,
  '加载仓库收发汇总'
);
onPageReturn(refresh);

const counts = computed(() =>
  Object.values(result.value?.counts ?? {}).filter((count): count is number => count !== null)
);
const total = computed(() => counts.value.reduce((sum, count) => sum + count, 0));
const bars = computed(() => {
  const largest = Math.max(1, ...counts.value);
  return warehouseQueues.map(queue => {
    const count = result.value?.counts[queue] ?? null;
    return { queue, count, label: queueLabels[queue].short, width: `${((count ?? 0) / largest) * 100}%` };
  });
});
</script>

<template>
  <PagePanel title="仓库收发汇总" class="warehouse-activity">
    <template #actions><OptionSwitch v-model="period" label="仓库收发统计周期" :options="periodOptions" /></template>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="!result" loading text="正在加载汇总…" />
    <template v-else>
      <p class="mb-4px text-12px text-secondary">{{ result.start_date }} 至 {{ result.end_date }}</p>
      <button
        v-for="bar in bars"
        :key="bar.queue"
        type="button"
        class="bar-row"
        :data-activity="bar.queue"
        :disabled="bar.count === null"
        @click="emit('select', { type: 'activity', period, queue: bar.queue })"
      >
        <span>{{ bar.label }}</span>
        <span class="track" aria-hidden="true"><i :style="{ width: bar.width }"></i></span>
        <strong v-if="bar.count !== null" class="text-right font-600">
          {{ bar.count }}
          <small class="text-12px text-secondary font-400">笔</small>
        </strong>
        <small v-else class="text-right text-12px text-secondary">无权限</small>
      </button>
      <footer class="mt-8px flex items-center gap-8px border-t-1 border-line border-solid pt-10px">
        <span class="font-500">{{ counts.length ? `已办收发 ${total} 笔` : '无可查看的收发记录' }}</span>
        <ElButton
          class="ml-auto"
          link
          type="primary"
          :disabled="!counts.length"
          @click="emit('select', { type: 'activity', period, queue: 'all' })"
        >
          查看收发记录
        </ElButton>
      </footer>
    </template>
  </PagePanel>
</template>

<style scoped lang="scss">
.bar-row {
  display: grid;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 7px 0;
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;
  grid-template-columns: 64px minmax(0, 1fr) 64px;

  &:hover:not(:disabled) {
    background: var(--erp-color-hover);
  }

  &:disabled {
    cursor: default;
  }
}

.track {
  height: 8px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--erp-color-neutral-hover);

  i {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--erp-color-brand);
  }
}
</style>
