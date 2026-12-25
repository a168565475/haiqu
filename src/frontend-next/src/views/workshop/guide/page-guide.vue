<script setup lang="ts">
import type { GuideStep } from '@/hooks/use-step-guide';
import { markGuideStart } from '@/components/guide/guide-running';
import StepGuide from '@/components/guide/step-guide.vue';
import type { PlanCategory } from '@/types/productionScheduling';
import type { GuideTopic } from './guide-topics';
import GuideTaskPicker from './guide-task-picker.vue';

/** 填写页里的引导：现在这一步的气泡，以及“换一张单”的窗口 */
defineProps<{ step?: GuideStep; phases: string[]; topic: GuideTopic; category?: PlanCategory }>();
const emit = defineEmits<{ close: [] }>();
const picking = defineModel<boolean>('picking', { required: true });
markGuideStart();
</script>

<template>
  <StepGuide v-if="step" :step="step" :phases="phases" @close="emit('close')" />
  <GuideTaskPicker v-if="picking" v-model="picking" :topic="topic" :category="category" />
</template>
