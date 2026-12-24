<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import type { PlanCategory } from '@/types/productionScheduling';
import { closeOpenedColors } from '@/views/workshop/guide/color-counts';
import { leaveField, useGuideFinish } from '@/views/workshop/guide/guide-finish';
import PageGuide from '@/views/workshop/guide/page-guide.vue';
import { followFocusedRow } from '@/views/workshop/guide/table-rows';
import { colorReceiptSteps, countArea, metalReceiptSteps, receiptArea, receiptPhases } from './receipt-steps';
import type { ColorReceiptForm, MetalReceiptForm, ReceiptGuideActions } from './receipt-steps';

/** “教我半成品入库”：金工、裁剪、车缝三种入库单共用，点了才加载 */
const props = defineProps<{ metal?: MetalReceiptForm; color?: ColorReceiptForm }>();
const emit = defineEmits<{ close: [] }>();
const route = useRoute();
const pageActive = usePageActive();
const picking = ref(false);
const line = ref(0);
const settled = ref(new Set<string>());
const form = (props.metal ?? props.color)!;
const planCategory = computed(() => route.query.plan_category as PlanCategory | undefined);

const running = computed(
  () =>
    pageActive.value &&
    ![picking, form.loading, form.saving].some(item => item.value) &&
    // 正在看入库依据的说明
    props.metal?.dialog.value !== 'basis'
);

function settle(key: string) {
  settled.value = new Set([...settled.value, key]);
  leaveField();
}

const actions: ReceiptGuideActions = {
  settle,
  applyColors: () => {
    leaveField();
    props.color?.applyColors();
  },
  closeCounts: key => {
    settle(key);
    closeOpenedColors(countArea);
  },
  changeTask: () => {
    picking.value = true;
  }
};

const { current, focused } = useStepGuide(
  () => {
    const state = { line: line.value, settled: settled.value };
    return props.metal
      ? metalReceiptSteps(props.metal, state, actions)
      : colorReceiptSteps(props.color!, state, actions);
  },
  () => running.value
);
followFocusedRow(focused, receiptArea, line);
// 换了颜色或裁片，明细行会重新生成，从头带
watch(
  () => props.color?.entryLines.value.map(row => row.rowKey).join(),
  () => {
    line.value = 0;
    settled.value = new Set();
  }
);
useGuideFinish(
  form.submitted,
  { title: '入库单交上去了', message: '等仓库分好库区、确认收货，才算入库。在「半成品入库记录」里能看到进度。' },
  () => emit('close')
);
</script>

<template>
  <PageGuide
    v-model:picking="picking"
    :step="current"
    :phases="receiptPhases"
    topic="semi"
    :category="planCategory"
    @close="emit('close')"
  />
</template>
