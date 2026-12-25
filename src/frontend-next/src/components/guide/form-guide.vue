<script setup lang="ts" generic="Value">
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import type { GuideStep } from '@/hooks/use-step-guide';
import type { DocGuide } from './doc-guide';
import type { GuideContext } from './guide-context';
import { leaveField, useGuideFinish } from './guide-finish';
import type { GuideNotice } from './guide-finish';
import StepGuide from './step-guide.vue';
import { markGuideStart } from './guide-running';
import { followFocusedRow } from './table-rows';

/** 带着填一张单：各页只给出步骤，跟着哪一行、说过“好了”的步骤和收尾都在这里 */
const props = defineProps<{
  steps: (guide: GuideContext) => GuideStep[];
  phases: string[];
  /** 正在读取、提交，或开着无关的窗口 */
  paused?: boolean;
  /** 明细表所在的区；用户点别的行，引导跟过去 */
  area?: string;
  /** 换了单子或明细重新生成时从头带 */
  resetKey?: string;
  /** 直接读状态，不等页面重画：办完的同时窗口可能就关了 */
  finished: () => boolean;
  notice: () => GuideNotice;
  /** “换一张单”时列出的单子 */
  docs?: DocGuide<Value>;
}>();
const emit = defineEmits<{ close: []; pick: [value: Value] }>();
const DocPicker = defineAsyncComponent(() => import('./doc-picker.vue'));

markGuideStart();
const pageActive = usePageActive();
const line = ref(0);
const settled = ref(new Set<string>());
const picking = ref(false);
const running = computed(() => pageActive.value && !props.paused && !props.finished() && !picking.value);

const context = computed<GuideContext>(() => ({
  line: line.value,
  settled: settled.value,
  settle: key => {
    settled.value = new Set([...settled.value, key]);
    leaveField();
  },
  release: leaveField,
  changeDoc: props.docs && (() => (picking.value = true))
}));
const { current, focused } = useStepGuide(
  () => props.steps(context.value),
  () => running.value
);
if (props.area) followFocusedRow(focused, props.area, line);
watch(
  () => props.resetKey,
  () => {
    line.value = 0;
    settled.value = new Set();
  }
);
useGuideFinish(
  () => props.finished(),
  () => props.notice(),
  () => emit('close')
);
</script>

<template>
  <StepGuide v-if="current" :step="current" :phases="phases" @close="emit('close')" />
  <DocPicker v-if="docs && picking" v-model="picking" :guide="docs" @pick="emit('pick', $event as Value)" />
</template>
