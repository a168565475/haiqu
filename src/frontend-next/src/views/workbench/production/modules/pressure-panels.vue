<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { BoardSection, ProductionBoardOrder, ProductionBoardOrders } from '@/types/boards';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone, planMenu, planPage } from '../../components/plan-pages';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';
import { processPressure, stuckAt } from '../order-pressure';
import type { Pressure } from '../order-pressure';

/** 哪道工序压得最多，最急的单卡在哪。按全部未完成的单统计，不受上面筛选影响 */
const props = defineProps<{ section: BoardSection<ProductionBoardOrders> | null; error: string }>();
const emit = defineEmits<{ retry: [] }>();

const TOP = 6;
const auth = useAuthStore();
const router = useRouter();
const orders = computed(() => props.section?.data ?? null);
const readable = computed(() => orders.value?.schedules_readable !== false);
const pressure = computed(() => (orders.value && readable.value ? processPressure(orders.value) : []));
const largest = computed(() => Math.max(1, ...pressure.value.map(row => row.total)));
const urgent = computed(() => orders.value?.items.slice(0, TOP) ?? []);
const share = (count: number) => `${(count / largest.value) * 100}%`;

/** 工单很多时只统计交期最早的一批，要写明 */
const scope = computed(() => {
  const data = orders.value;
  if (!data) return '';
  return data.total > data.items.length ? `交期最早的 ${data.items.length} 单` : `全部 ${data.total} 张没做完的单`;
});
const message = computed(() => {
  if (!props.section) return '';
  return props.section.reason || '没有未完成的生产任务单。';
});

const pageOf = (row: Pressure) => (row.key === 'UNSCHEDULED' ? { name: 'workshop-scheduling' } : planPage(row.key));
const canOpen = computed(() => canOpenPage(planMenu, auth));
const open = (order: ProductionBoardOrder) => router.push(taskPage(order));
function taskPage(order: ProductionBoardOrder) {
  return { path: `/production-tasks/${encodeURIComponent(order.id)}` };
}
const title = (order: ProductionBoardOrder) =>
  `${order.task_number} ${order.product}${order.product_count > 1 ? ` 等 ${order.product_count} 款` : ''}`;
function stageClass(stage: ProductionBoardOrder['stages'][number]) {
  if (stage.state === 'DONE') return 'is-done';
  return stage.overdue ? 'is-late' : '';
}
</script>

<template>
  <div class="pressure-panels">
    <PagePanel title="哪道工序压得最多" :note="scope" data-module="pressure">
      <SectionState v-if="error" :error="error" @retry="emit('retry')" />
      <SectionState v-else-if="!section" loading text="正在统计各工序…" />
      <SectionState v-else-if="!orders?.items.length" :text="message" />
      <SectionState v-else-if="!readable" text="当前账号没有查看排产的权限。" />
      <template v-else>
        <component
          :is="canOpen ? 'RouterLink' : 'div'"
          v-for="row in pressure"
          :key="row.key"
          class="pressure-row"
          :data-process="row.key"
          :to="canOpen ? pageOf(row) : undefined"
        >
          <span class="font-500">{{ row.name }}</span>
          <span class="bar" aria-hidden="true">
            <i class="late" :style="{ width: share(row.late) }"></i>
            <i :style="{ width: share(row.total - row.late) }"></i>
          </span>
          <span class="text-right">
            <b class="text-16px font-600">{{ row.total }}</b>
            单
            <small v-if="row.late" class="block text-12px text-danger">{{ row.late }} 单已过期限</small>
          </span>
        </component>
        <p class="mt-8px flex gap-16px text-12px text-secondary">
          <span class="legend is-late">过了期限还没做完</span>
          <span class="legend">还没到期限</span>
        </p>
      </template>
    </PagePanel>

    <PagePanel title="最急的单卡在哪" note="交期早的在前" flush data-module="stuck">
      <SectionState v-if="error" :error="error" @retry="emit('retry')" />
      <SectionState v-else-if="!section" loading text="正在读取任务单…" />
      <SectionState v-else-if="!urgent.length" :text="message" />
      <template v-else>
        <UrgentRow
          v-for="order in urgent"
          :key="order.id"
          :tag="dayTag(order.days_to_due)"
          :tone="dayTone(order.days_to_due)"
          :title="title(order)"
          :note="readable ? stuckAt(order) : order.status_display"
          @open="open(order)"
        >
          <span v-if="readable && order.stages.length" class="stages">
            <span
              v-for="stage in order.stages"
              :key="stage.key"
              class="stage"
              :class="stageClass(stage)"
              :title="stage.note"
            >
              {{ stage.label }}
            </span>
          </span>
          <template #action><ActionLink :to="taskPage(order)" label="去看" :subject="order.task_number" /></template>
        </UrgentRow>
      </template>
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.pressure-panels {
  display: grid;
  flex: none;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
}

.pressure-row {
  display: grid;
  min-height: 46px;
  align-items: center;
  gap: 12px;
  color: inherit;
  grid-template-columns: 64px minmax(0, 1fr) 92px;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }
}

a.pressure-row:hover {
  background: var(--erp-color-hover);
}

.bar {
  display: flex;
  height: 14px;
  overflow: hidden;
  border-radius: 7px;
  background: var(--erp-color-neutral-hover);

  i {
    background: var(--erp-color-brand);
    transition: width 0.5s ease;
  }

  .late {
    background: var(--erp-color-danger);
  }
}

.legend::before {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 6px;
  border-radius: 2px;
  background: var(--erp-color-brand);
  content: '';
}

.legend.is-late::before {
  background: var(--erp-color-danger);
}

.stages {
  display: flex;
  flex: none;
  gap: 4px;
}

.stage {
  padding: 2px 8px;
  border-radius: 4px;
  color: var(--erp-color-text-secondary);
  background: var(--erp-color-neutral-hover);
  font-size: 12px;

  &.is-done {
    color: var(--erp-color-success);
    background: var(--erp-color-success-soft);
  }

  &.is-late {
    color: var(--erp-color-danger);
    background: var(--erp-color-danger-soft);
  }
}

@container (max-width: 1080px) {
  .stages {
    display: none;
  }
}

@container (max-width: 760px) {
  .pressure-panels {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
