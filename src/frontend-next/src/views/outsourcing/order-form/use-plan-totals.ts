import { computed } from 'vue';
import {
  outsourcingLineAmount,
  outsourcingLineArea,
  sumOutsourcingAmounts,
  sumOutsourcingAreas
} from '@/utils/outsourcingPrices';
import { numberText } from './plan-text';
import type { MaterialEntry } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';
import type { SharedTerms } from './use-shared-terms';

function sumByUnit(items: Array<{ unit: string; quantity: number }>) {
  const totals = new Map<string, number>();
  for (const { unit, quantity } of items) totals.set(unit, (totals.get(unit) || 0) + quantity);
  return [...totals];
}

/** 底部合计、提示文字，以及旧请求随单材料的回看 */
export function usePlanTotals(state: FormState, parts: { catalog: Catalog; lines: PlanLines; terms: SharedTerms }) {
  const { entry, context, pending, loading, sourceLoading, error, taskId, productId } = state;
  const { combined, productGroups, craftId } = parts.catalog;
  const { editorGroups, groupedPrinting, partFlow, feesDeferred, rowUnit } = parts.lines;
  const { entered, planEntries } = parts.terms;
  const { cutting, quantityUnit, categoryName } = entry;

  // 旧版已提交的请求仍按原编号核对，随单材料只供回看。
  const materialRows = computed<MaterialEntry[]>(() => {
    const lines = new Map(pending.value?.materials?.map(line => [line.bom_line_id, line]));
    return (context.value?.material_rows || []).flatMap(row => {
      const line = lines.get(row.bom_line_id);
      if (!line) return [];
      if (row.external_supply) return [{ ...row, quantity: '', factoryId: '', zoneId: '' }];
      const factoryId = 'factory_id' in line ? line.factory_id : '';
      return [{ ...row, quantity: line.quantity, factoryId, zoneId: line.zone_id || '' }];
    });
  });

  const selectedProductQuantity = computed(() => {
    const items = productGroups.value.flatMap(({ product }) =>
      product ? [{ unit: product.unit, quantity: Number(product.quantity) }] : []
    );
    return sumByUnit(items)
      .map(([unit, count]) => `${count.toLocaleString('zh-CN')} ${unit}`)
      .join('、');
  });
  const totalText = computed(() => {
    if (!combined.value && !partFlow.value) {
      return `${numberText(entered.value.reduce((sum, row) => sum + Number(row.quantity), 0))} ${quantityUnit}`;
    }
    const items = planEntries.value.map(({ row }) => ({ unit: rowUnit(row), quantity: Number(row.quantity) }));
    return (
      sumByUnit(items)
        .map(([unit, quantity]) => `${numberText(quantity)} ${unit}`)
        .join('、') || '0'
    );
  });
  const totalArea = computed(() =>
    cutting
      ? null
      : sumOutsourcingAreas(planEntries.value.map(({ row }) => outsourcingLineArea(row.quantity, row.unit_area_sqm)))
  );
  const plannedAmount = computed(() => {
    if (feesDeferred.value) return null;
    return sumOutsourcingAmounts(
      planEntries.value
        .filter(line => !line.internal)
        .map(({ row }) => outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm))
    );
  });
  const factoryCount = computed(
    () => new Set([...entered.value, ...materialRows.value].map(row => row.factoryId).filter(Boolean)).size
  );

  const planWarnings = computed(() =>
    editorGroups.value.flatMap(group => {
      const showBlockers = group.rows.length || !combined.value || groupedPrinting.value;
      const reasons = [
        ...(showBlockers ? group.context?.blockers || [] : []),
        ...group.rows
          .filter(row => row.processing_not_enabled_reason)
          .map(row => `${row.part_name}：${row.processing_not_enabled_reason}`)
      ];
      return reasons.map(reason => (combined.value ? `${group.label}：${reason}` : reason));
    })
  );
  const emptyMessage = computed(() => {
    if (loading.value || sourceLoading.value) return `正在加载${categoryName}BOM…`;
    if (error.value) return error.value;
    if (!taskId.value) return '请先选择生产任务单，再选择产品';
    if (!productId.value) return '请选择产品';
    if (cutting && !craftId.value) return entry.missingCraft;
    return context.value?.blockers.join('；') || `该产品暂无可外发的${categoryName}部位`;
  });

  return {
    materialRows,
    selectedProductQuantity,
    totalText,
    totalArea,
    plannedAmount,
    factoryCount,
    planWarnings,
    emptyMessage
  };
}

export type PlanTotals = ReturnType<typeof usePlanTotals>;
