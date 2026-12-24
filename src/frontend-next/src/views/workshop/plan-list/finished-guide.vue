<script setup lang="ts">
import { computed, ref, toRef } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import { leaveField, useGuideFinish } from '@/components/guide/guide-finish';
import { followFocusedRow } from '@/components/guide/table-rows';
import PageGuide from '../guide/page-guide.vue';
import { finishedArea, finishedPhases, finishedSteps } from './finished-steps';
import type { FinishedReceipt } from './finished-steps';

/** “教我成品入库”：在真实的入库窗口上一步步带着做，点了才加载 */
const props = defineProps<{ receipt: FinishedReceipt; submitted: boolean }>();
const emit = defineEmits<{ close: [] }>();
const pageActive = usePageActive();
const picking = ref(false);
const line = ref(0);
const restSkipped = ref(false);
const running = computed(
  () => pageActive.value && !picking.value && !props.receipt.loading && !props.receipt.saving && !props.submitted
);

const { current, focused } = useStepGuide(
  () =>
    finishedSteps(
      props.receipt,
      { line: line.value, restSkipped: restSkipped.value },
      {
        skipRest: () => {
          restSkipped.value = true;
          leaveField();
        },
        changeTask: () => {
          picking.value = true;
        }
      }
    ),
  () => running.value
);
followFocusedRow(focused, finishedArea, line);
useGuideFinish(
  toRef(props, 'submitted'),
  { title: '成品入库单交上去了', message: '等仓库选好库位、确认收货，才算入库。在「成品入库记录」里能看到进度。' },
  () => emit('close')
);
</script>

<template>
  <PageGuide
    v-model:picking="picking"
    :step="current"
    :phases="finishedPhases"
    topic="finished"
    category="ASSEMBLY"
    @close="emit('close')"
  />
</template>
