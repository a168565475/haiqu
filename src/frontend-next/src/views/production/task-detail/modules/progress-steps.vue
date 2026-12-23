<script setup lang="ts">
import { computed } from 'vue';
import StepBar from '@/components/page/step-bar.vue';
import type { ProductionTaskStatus } from '@/types/productionTask';
import { progressSteps } from '../task-progress';

const props = defineProps<{ status: ProductionTaskStatus; pmcApproval: boolean }>();
const steps = computed(() => progressSteps(props.status, props.pmcApproval));
const current = computed(() => steps.value.findIndex(step => step.status === props.status));
const stopped = computed(() => ['PAUSED', 'CANCELLED'].includes(props.status));
</script>

<template>
  <StepBar label="生产进度" :steps="steps.map(step => step.label)" :current="current" :stopped="stopped" />
</template>
