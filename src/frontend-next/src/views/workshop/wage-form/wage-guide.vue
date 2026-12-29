<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import type { PlanCategory } from '@/types/productionScheduling';
import { leaveField, useGuideFinish } from '@/components/guide/guide-finish';
import { followFocusedRow } from '@/components/guide/table-rows';
import PageGuide from '../guide/page-guide.vue';
import { injectWageForm } from './use-wage-form';
import { wageGuidePhases, wageSteps, wageTable } from './wage-steps';

/** “教我新建工价”：在真实的填写页上一步步带着做，点了才加载 */
const emit = defineEmits<{ close: [] }>();
const wage = injectWageForm();
const pageActive = usePageActive();
const picking = ref(false);
const line = ref(0);
const progress = reactive({ restSkipped: false, pipe: 0, corrected: false });

const running = computed(
  () =>
    pageActive.value &&
    Boolean(wage.context.value) &&
    ![wage.loading, wage.loadError, wage.saving, wage.historyVisible, wage.editingScheme, picking].some(
      item => item.value
    )
);
const phases = computed(() => wageGuidePhases(wage));
const planCategory = computed(() => (wage.selectedPlanCategory.value || undefined) as PlanCategory | undefined);
const actions = {
  release: leaveField,
  skipRest: () => {
    progress.restSkipped = true;
    leaveField();
  },
  corrected: () => {
    progress.corrected = true;
    leaveField();
  },
  showPipe: (index: number) => {
    progress.pipe = index;
  },
  changeTask: () => {
    picking.value = true;
  }
};
const { current, focused } = useStepGuide(
  () => wageSteps(wage, { ...progress, line: line.value }, actions),
  () => running.value
);
followFocusedRow(focused, wageTable, line);

// 直接点了后面那根管子的工序，也跟过去
watch(focused, element => {
  const pipe = element?.closest('[data-testid="metal-pipe"]');
  if (pipe) progress.pipe = [...document.querySelectorAll('[data-testid="metal-pipe"]')].indexOf(pipe);
});
watch(wage.metalOperationPickerVisible, () => {
  progress.pipe = 0;
});
// 换了方案或工艺，重新从头带
watch(
  () => [wage.form.operationProductName, wage.selectedCraftId.value],
  () => {
    line.value = 0;
    progress.restSkipped = false;
  }
);
useGuideFinish(
  wage.submitted,
  { title: '工价交上去了', message: '先等厂长批准，再等总经理批准。都批了，就能按这个工价报工。' },
  () => emit('close')
);
</script>

<template>
  <PageGuide
    v-model:picking="picking"
    :step="current"
    :phases="phases"
    topic="wage"
    :category="planCategory"
    @close="emit('close')"
  />
</template>
