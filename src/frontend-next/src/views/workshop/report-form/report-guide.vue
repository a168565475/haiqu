<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { usePageActive } from '@/composables/usePageActive';
import { useStepGuide } from '@/hooks/use-step-guide';
import type { PlanCategory } from '@/types/productionScheduling';
import { leaveField, useGuideFinish } from '@/components/guide/guide-finish';
import { followFocusedRow } from '@/components/guide/table-rows';
import PageGuide from '../guide/page-guide.vue';
import { reportPhases, reportSteps, reportTable } from './report-steps';
import { injectReportForm } from './use-report-form';

/** “教我报工”：在真实的填写页上一步步带着做，点了才加载 */
const props = defineProps<{ paused: boolean }>();
const emit = defineEmits<{ close: [] }>();
const report = injectReportForm();
const pageActive = usePageActive();
const picking = ref(false);
const line = ref(0);
const restSkipped = ref(false);
const corrected = ref(false);
const planCategory = computed(() => (report.reportCategory.value || undefined) as PlanCategory | undefined);

/** 工价方案还在读时先不说话，免得闪一下“不能报工” */
const pricing = computed(() => {
  const { scheduleProductId, workshopId, craftId } = report.form;
  return Boolean(scheduleProductId && workshopId && craftId) && !report.scheme.value && !report.priceError.value;
});
const running = computed(
  () =>
    pageActive.value &&
    !props.paused &&
    Boolean(report.context.value) &&
    ![report.loading, report.saving, picking, pricing].some(item => item.value)
);
const { current, focused } = useStepGuide(
  () =>
    reportSteps(
      report,
      { line: line.value, restSkipped: restSkipped.value, corrected: corrected.value },
      {
        release: leaveField,
        closeQuantities: () => {
          leaveField();
          // 浮层点外面才收起
          const opened = report.reportRows.value.find(row =>
            document.getElementById(`wr-report-quantities-${row.key}`)
          );
          if (opened) document.getElementById(`wr-quantity-summary-${opened.key}`)?.click();
        },
        skipRest: () => {
          restSkipped.value = true;
          leaveField();
        },
        corrected: () => {
          corrected.value = true;
          leaveField();
        },
        changeTask: () => {
          picking.value = true;
        }
      }
    ),
  () => running.value
);
followFocusedRow(focused, reportTable, line);
// 换了产品、工艺或日期，工序行会重新生成，从头带
watch(report.scheme, () => {
  line.value = 0;
  restSkipped.value = false;
});
useGuideFinish(
  report.submitted,
  () =>
    report.isEdit.value
      ? { title: '改好了', message: '数量和工钱已经按新的算。' }
      : { title: '报工交上去了', message: '已经算进报工记录。报错了，在报工记录里点「教我改报工」。' },
  () => emit('close')
);
</script>

<template>
  <PageGuide
    v-model:picking="picking"
    :step="current"
    :phases="reportPhases(report.isEdit.value)"
    topic="report"
    :category="planCategory"
    @close="emit('close')"
  />
</template>
