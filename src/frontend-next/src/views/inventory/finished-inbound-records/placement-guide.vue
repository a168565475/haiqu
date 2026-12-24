<script setup lang="ts">
import { computed } from 'vue';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { placementGuide } from './placement-docs';
import { placementPhases, placementSteps } from './placement-steps';
import type { PlacementState } from './use-placement';

/** “教我确认入库”（成品）：点了才加载 */
const props = defineProps<{ state: PlacementState }>();
const emit = defineEmits<{ close: []; pick: [row: FinishedRecord] }>();
const { placementTarget, placementLoading, confirming, deleting, confirmed } = props.state;

const paused = computed(() => placementLoading.value || Boolean(confirming.value || deleting.value));
const steps = (guide: GuideContext) => placementSteps(props.state, guide);
const notice = { title: '入库办好了', message: '已经算进成品库存。在「成品汇总」里能看到。' };
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="placementPhases"
    :paused="paused"
    :reset-key="placementTarget?.id"
    :finished="() => confirmed"
    :notice="() => notice"
    :docs="placementGuide"
    @pick="emit('pick', $event)"
    @close="emit('close')"
  />
</template>
