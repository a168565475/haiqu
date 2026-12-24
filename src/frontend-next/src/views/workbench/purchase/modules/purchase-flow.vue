<script setup lang="ts">
import { computed } from 'vue';
import { AlarmClock, Calendar, ShoppingCart, Van } from '@element-plus/icons-vue';
import type { PurchaseTodoKey, PurchaseWorkbenchSummary } from '@/types/purchaseWorkbench';
import FlowGroup from '../../components/flow-group.vue';
import type { FlowStep } from '../../components/flow-group.vue';

type Step = Exclude<PurchaseTodoKey, 'shortage'>;

/** 材料从没下单到该到货，每一步压了多少 */
const props = defineProps<{ summary: PurchaseWorkbenchSummary }>();
const emit = defineEmits<{ select: [key: Step] }>();

const steps: Array<Omit<FlowStep<Step>, 'count'>> = [
  { key: 'unstarted', title: 'BOM 已确认未下单', unit: '张任务', icon: ShoppingCart, tone: 'normal' },
  { key: 'near_due', title: '临期未到齐', unit: '项', icon: Van, tone: 'normal' },
  { key: 'due_today', title: '今天应到', unit: '项', icon: Calendar, tone: 'today' },
  { key: 'overdue', title: '逾期未到齐', unit: '项', icon: AlarmClock, tone: 'late' }
];
const longest = computed(() => Math.max(0, ...(props.summary.overdue_suppliers ?? []).map(item => item.days)));
const flow = computed(() =>
  steps.map(step => ({
    ...step,
    count: props.summary.counts[step.key],
    wait: step.key === 'overdue' && longest.value ? `最久晚 ${longest.value} 天` : ''
  }))
);
</script>

<template>
  <FlowGroup title="材料走到哪一步" chain :steps="flow" @select="emit('select', $event)" />
</template>
