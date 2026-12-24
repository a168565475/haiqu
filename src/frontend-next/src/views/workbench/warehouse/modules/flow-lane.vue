<script setup lang="ts">
import { computed } from 'vue';
import { Box, Promotion, RefreshLeft, SetUp, Van } from '@element-plus/icons-vue';
import type { WarehouseCard, WarehouseQueue } from '@/types/warehouseWorkbench';
import { queueLabels, queueSubtitle } from '@/views/workbench/WarehouseWorkbenchDisplay';
import FlowCard from '../../components/flow-card.vue';
import { urgency, waitText } from '../warehouse-flow';

/** 一类收发：压了几张、最急的一张等了多久。整块可点，打开这一类的清单 */
const props = defineProps<{ queue: WarehouseQueue; card: WarehouseCard; today: string; side: 'in' | 'out' }>();

const icons = { purchase: Van, returns: RefreshLeft, inbound: Box, issue: SetUp, dispatch: Promotion };
const tone = computed(() => {
  if (!props.card.available) return 'hidden';
  if (!props.card.count) return 'idle';
  return urgency(props.queue, props.card.preview?.date ?? null, props.today);
});
const wait = computed(() => {
  const { preview, count } = props.card;
  if (!count || !preview) return '';
  const text = waitText(props.queue, preview.date, props.today);
  return count > 1 ? `最急的${text}` : text;
});
const note = computed(() => (tone.value === 'idle' ? '没有要办的' : queueSubtitle(props.queue, props.card)));
</script>

<template>
  <FlowCard
    :icon="icons[queue]"
    :title="queueLabels[queue].title"
    :count="card.count"
    :unit="queue === 'issue' ? '个任务' : '张'"
    :tone="tone"
    :wait="wait"
    :note="note"
    :pipe="side === 'in' ? 'right' : 'left'"
    :data-queue="queue"
    :disabled="!card.available"
  />
</template>
