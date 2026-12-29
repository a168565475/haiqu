<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { outsourcingPriceError } from '@/utils/outsourcingPrices';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import type { TubeFactory } from '@/types/tubeOutsourcing';
import { createGuides, createPage } from '../order-list/create-docs';
import type { CreateCraft, CreateTask } from '../order-list/create-docs';
import { useTubeOrderFormContext } from './form-context';
import { planArea, planPhases, planSteps, powderArea } from './plan-steps';
import type { PlanGuideRow, PlanGuideState } from './plan-steps';
import type { PlanEntry } from './plan-types';

/** “教我开外发单”：在真实的填写页上一步步带着做，点了才加载 */
const emit = defineEmits<{ close: [] }>();
const form = useTubeOrderFormContext();
const router = useRouter();
const powder = !form.entry.cutting;
const craft = form.entry.craftCode as CreateCraft;

function dateIssue(date: string): PlanGuideRow['dateIssue'] {
  if (!date) return 'missing';
  return date < form.sendDate.value ? 'early' : '';
}

const perSquare = (row: PlanEntry) => row.priceUnit === 'SQUARE_METER';
function powderRow(row: PlanEntry, quantity: number, factories: TubeFactory[]): PlanGuideRow {
  return {
    name: row.part_name,
    unit: '支',
    quantity,
    factory: factories.find(factory => factory.id === row.factoryId)?.name ?? '',
    dateIssue: dateIssue(form.lineDate(row)),
    per: perSquare(row) ? '㎡' : '支',
    areaMissing: perSquare(row) && !Number(row.unit_area_sqm),
    price: row.unitPrice,
    priceIssue: outsourcingPriceError(row.unitPrice)
  };
}
/** 几款一起喷时，同一种管材并成一行 */
const powderRows = computed<PlanGuideRow[]>(() =>
  form.powderPlan.value
    ? form.powderGroups.value.map(line => powderRow(line.first.row, line.total, line.first.group.factories))
    : form.visibleGroups.value.flatMap(group =>
        group.lines.map(({ row }) => powderRow(row, Number(row.quantity) || 0, group.factories))
      )
);
const pieceRows = computed<PlanGuideRow[]>(() =>
  form.visibleGroups.value.flatMap(group =>
    group.lines.map(({ row, fabric }) => ({
      name: row.part_name,
      unit: form.rowUnit(row),
      quantity: Number(fabric?.quantity ?? row.quantity) || 0,
      factory: group.factories.find(factory => factory.id === row.factoryId)?.name ?? '',
      dateIssue: dateIssue(form.lineDate(row)),
      per: form.rowUnit(row),
      areaMissing: false,
      price: row.unitPrice,
      priceIssue: outsourcingPriceError(row.unitPrice)
    }))
  )
);
const blocked = computed(() => {
  const stuck = form.editorGroups.value.find(group => group.loadError || (group.context && !group.context.ready));
  if (!stuck) return '';
  const reason = stuck.loadError?.message || stuck.context?.blockers.join('；') || '当前 BOM 不可用';
  return [stuck.label, reason].filter(Boolean).join('：');
});
const state = computed<PlanGuideState>(() => ({
  kind: craft,
  area: form.powderPlan.value ? powderArea : planArea,
  submitText: form.entry.submitText,
  pending: Boolean(form.pending.value),
  hasTask: Boolean(form.taskId.value),
  chosen: form.selectedProductIds.value.length,
  available: form.products.value.length,
  blocked: blocked.value,
  picking: form.piecePickerVisible.value,
  rows: powder ? powderRows.value : pieceRows.value,
  sharedFactory: form.commonFactories.value.length > 0,
  feesDeferred: form.feesDeferred.value,
  sendDate: form.sendDate.value,
  confirming: form.dialog.value === 'confirm',
  issue: form.planIssue()
}));

const paused = computed(
  () =>
    !form.canCreate.value ||
    [form.loading, form.sourceLoading, form.saving, form.identityBlocked, form.storageError].some(item => item.value) ||
    ['change', 'removeProducts'].includes(form.dialog.value) ||
    Boolean(form.error.value && !form.pending.value)
);
const steps = (guide: GuideContext) => planSteps(state.value, guide);
const notice = () => ({
  title: `外发单 ${form.savedOrder.value} 开好了`,
  message: '料送出去时，仓库在「委外管理」里点「材料发出」。'
});
const change = (task: CreateTask) => router.push(createPage(craft, task, true));
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="planPhases"
    :paused="paused"
    :area="state.area"
    :reset-key="form.selectedProductIds.value.join()"
    :finished="() => Boolean(form.savedOrder.value)"
    :notice="notice"
    :docs="createGuides[craft]"
    @pick="change"
    @close="emit('close')"
  />
</template>
