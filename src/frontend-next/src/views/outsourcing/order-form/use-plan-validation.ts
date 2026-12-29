import { outsourcingLineArea, outsourcingPriceError } from '@/utils/outsourcingPrices';
import { wholeTubeQuantity } from '@/utils/tubeOutsourcing';
import type { PlanEntry } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';
import type { PlanTotals } from './use-plan-totals';
import type { SharedTerms } from './use-shared-terms';

interface ValidationParts {
  catalog: Catalog;
  lines: PlanLines;
  terms: SharedTerms;
  totals: PlanTotals;
}

/** 保存前逐行核对，提示第一处要改的地方 */
export function usePlanValidation(state: FormState, parts: ValidationParts) {
  const { entry, context, rows, sendDate, productId, productSourceErrors, canCreate, locked, dialog, warn } = state;
  const { combined, product, productGroups, factories } = parts.catalog;
  const { lineDate, preparedGroups, printPieces, feesDeferred, sewingPlan } = parts.lines;

  function dateIssue(row: PlanEntry) {
    const date = lineDate(row);
    if (!date) return '请填写预计回货日期';
    return date < sendDate.value ? '预计回货日期不能早于计划发出日期' : '';
  }
  const areaMissing = (row: PlanEntry) =>
    !entry.cutting && row.priceUnit === 'SQUARE_METER' && outsourcingLineArea(row.quantity, row.unit_area_sqm) === null;

  function activeRowIssue(row: PlanEntry): string {
    if ((printPieces.value && !row.quantity) || row.omittedQuantity !== undefined) return '';
    if (row.quantity.trim() && wholeTubeQuantity(row.quantity) === null) {
      return `${row.part_name}：计划数量须为非负整数。`;
    }
    if (row.blockers.length) return row.blockers.join('；');
    const date = Number(row.quantity) > 0 ? dateIssue(row) : '';
    if (date) return `${row.part_name}：${date}。`;
    if (!((wholeTubeQuantity(row.quantity) || 0) > 0)) return '';
    if (!factories.value.some(factory => factory.id === row.factoryId)) return `${row.part_name}：请选择一家加工厂。`;
    const price = feesDeferred.value ? '' : outsourcingPriceError(row.unitPrice);
    if (price) return `${row.part_name}：${price}`;
    return areaMissing(row) ? `${row.part_name}：BOM缺少有效的单支喷塑面积，请完善BOM或改为按支计价。` : '';
  }

  function activeProductIssue(): string {
    if (!canCreate.value) return '当前账号没有新建外发单权限。';
    const loadError = productSourceErrors.value.get(productId.value);
    if (loadError) return loadError.message;
    if (!context.value?.ready || !product.value) {
      return context.value?.blockers.join('；') || parts.totals.emptyMessage.value;
    }
    for (const row of rows.value) {
      const issue = activeRowIssue(row);
      if (issue) return issue;
    }
    if (parts.terms.entered.value.length) return '';
    return printPieces.value ? '请先勾选需要丝印的裁片。' : '请至少填写一项大于0的计划数量。';
  }

  type ProductGroup = (typeof productGroups.value)[number];
  type Draft = NonNullable<ProductGroup['draft']>;

  function groupRowIssue(row: PlanEntry, draft: Draft): string {
    if (!row.quantity.trim()) return '';
    const quantity = wholeTubeQuantity(row.quantity);
    if (quantity === 0) return '';
    if (quantity === null) return '计划数量须为非负整数';
    const issue = row.blockers[0] || dateIssue(row);
    if (issue) return issue;
    if (!draft.context.factories.some(factory => factory.id === row.factoryId)) return '请选择加工厂';
    const price = outsourcingPriceError(row.unitPrice);
    if (price) return price;
    return areaMissing(row) ? 'BOM缺少有效的单支喷塑面积，请完善BOM或改为按支计价' : '';
  }

  function groupIssue({ id, draft }: ProductGroup): string {
    const loadError = productSourceErrors.value.get(id);
    if (loadError?.message) return loadError.message;
    if (!draft) return '正在加载计划明细';
    if (!draft.context.ready) return draft.context.blockers.join('；') || '当前 BOM 不可用';
    for (const row of draft.rows) {
      const issue = groupRowIssue(row, draft);
      if (issue) return `${row.part_name} · ${issue}`;
    }
    const planned = draft.rows.some(
      row => (wholeTubeQuantity(row.quantity) || 0) > 0 || row.omittedQuantity !== undefined
    );
    return entry.printEntry || planned ? '' : '请至少填写一个部位的计划数量';
  }

  function firstIssue(): string {
    if (!sendDate.value) return '请填写计划发出日期。';
    if (!combined.value || !canCreate.value) return activeProductIssue();
    for (const group of productGroups.value) {
      const issue = groupIssue(group);
      if (issue) return `${group.product?.label || '所选产品'}：${issue}`;
    }
    if (preparedGroups.value.length) return '';
    return sewingPlan.value ? '请至少勾选一个车缝部位。' : '请先选择需要丝印的裁片。';
  }

  function validate(): boolean {
    const issue = firstIssue();
    if (issue) warn(issue);
    return !issue;
  }
  function checkDispatch() {
    if (!locked.value && validate()) dialog.value = 'confirm';
  }

  return { validate, checkDispatch, planIssue: firstIssue };
}

export type PlanValidation = ReturnType<typeof usePlanValidation>;
