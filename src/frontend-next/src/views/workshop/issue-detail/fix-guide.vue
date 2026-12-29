<script setup lang="ts">
import { computed } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import { markGuideStart } from '@/components/guide/guide-running';
import StepGuide from '@/components/guide/step-guide.vue';
import type { MaterialIssue } from '@/types/materialIssue';
import { fixPhases, fixSteps } from './fix-steps';

/** “教我改领料单”：说清这张单现在能不能改，能改就带去改；点了才加载 */
const props = defineProps<{ issue: MaterialIssue; canEdit: boolean; reason?: string; loading: boolean }>();
const emit = defineEmits<{ close: [] }>();
markGuideStart();
const pageActive = usePageActive();
const running = computed(() => pageActive.value && !props.loading);
const { current } = useStepGuide(
  () => fixSteps(props, () => emit('close')),
  () => running.value
);
</script>

<template>
  <StepGuide v-if="current" :step="current" :phases="fixPhases" @close="emit('close')" />
</template>
