import { isExplicitZeroPrice } from '../purchaseSetPricing';
import { isNonNegativeDecimal, isPositiveDecimal, isWeightLine, isWeightPipeLine } from './line-quantity';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';
import type { LineSummary } from './use-line-summary';

/** 保存草稿和确认采购前的检查，返回空字符串表示通过 */
export function useLineValidation(state: FormState, quantity: LineQuantity, summary: LineSummary) {
  const { isBatchMode, canWriteLines, groupEtag, lines, options, form } = state;
  const { selectedTaskId, isSampleSource, selectedBomId, source, sourceBlockerMessage } = state;
  const { effectivePurchaseQuantity, isPipePurchaseLine, pipeMeterError } = quantity;

  /** 弹窗里没填数量或单价的普通材料，视为这次不买 */
  function skippedInReview(line: PurchaseLineDraft, filled: string): boolean {
    return (
      !line.set_pricing &&
      (!filled || isExplicitZeroPrice(filled) || !line.unit_price.trim() || isExplicitZeroPrice(line.unit_price))
    );
  }

  function batchLineError(line: PurchaseLineDraft, index: number, reviewing: boolean): string {
    const byWeight = isWeightLine(line);
    const byBar = !byWeight && Boolean(line.raw_bar_length_m);
    const filled = (byBar ? effectivePurchaseQuantity(line) : line.actual_purchase_quantity).trim();
    if (reviewing) {
      if (skippedInReview(line, filled)) return '';
      if (!line.set_pricing && !isPositiveDecimal(line.unit_price)) {
        return `第 ${index + 1} 行采购单价应为大于 0、最多 4 位小数的数字。`;
      }
    }
    if (line.set_pricing && !isPositiveDecimal(filled)) {
      return `第 ${index + 1} 行属于套餐，请填写采购数量或从套餐中移除。`;
    }
    if (!filled) return '';
    if (!isNonNegativeDecimal(filled)) {
      return `第 ${index + 1} 行${byWeight ? '采购重量' : '实际采购数量'}应为大于或等于 0、最多 4 位小数的数字。`;
    }
    const meterError = byBar ? pipeMeterError(line, true) : '';
    return meterError ? `第 ${index + 1} 行：${meterError}` : '';
  }

  function batchError(selection: PurchaseLineDraft[], reviewLines?: PurchaseLineDraft[], allowEmpty = false): string {
    if (!canWriteLines.value || !groupEtag.value) return '采购需求不可用或版本信息缺失，请重新读取。';
    // 空白和零表示本批不采购；有输入但格式错误必须提示，不能过滤后漏单。
    for (const [index, line] of (reviewLines ?? lines.value).entries()) {
      const error = batchLineError(line, index, Boolean(reviewLines));
      if (error) return error;
    }
    if (selection.length || allowEmpty) return '';
    return reviewLines
      ? '本批暂无采购材料。普通材料的采购数量和单价都大于 0 才计入本批。'
      : '本批没有需要采购的材料。请填写采购数量，明确填 0 的单价会跳过本行。';
  }

  function sourceStateError(): string {
    if (!selectedTaskId.value) return '请先选择采购来源。';
    if (!isSampleSource.value && !selectedBomId.value) return '请选择本次要采购的产品 BOM。';
    if (source.value?.can_create) return '';
    if (source.value?.existing_purchase_order_number) {
      return `该采购来源已存在采购单 ${source.value.existing_purchase_order_number}，不能重复创建。`;
    }
    return sourceBlockerMessage.value || '所选 BOM 尚未校验、明细为空或已失效，暂不能保存采购草稿。';
  }

  function weightLineError(line: PurchaseLineDraft, index: number): string {
    const weight = line.actual_purchase_quantity.trim();
    const samplePipe = isPipePurchaseLine(line) && isWeightPipeLine(line);
    if ((!samplePipe || weight) && !isPositiveDecimal(weight)) {
      return `第 ${index + 1} 行实际采购重量应为大于 0、最多 4 位小数的数字。`;
    }
    if (
      isWeightPipeLine(line) &&
      (!samplePipe || line.raw_bar_weight_kg) &&
      !isPositiveDecimal(line.raw_bar_weight_kg || '')
    ) {
      return `第 ${index + 1} 行请填写大于 0、最多 4 位小数的每根标准重量。`;
    }
    if (
      samplePipe &&
      line.raw_bar_length_m &&
      (!/^\d{1,14}(?:\.\d{1,3})?$/.test(line.raw_bar_length_m) || Number(line.raw_bar_length_m) <= 0)
    ) {
      return `第 ${index + 1} 行每根长度应大于 0，最多三位小数。`;
    }
    return '';
  }

  function meterLineError(line: PurchaseLineDraft, index: number): string {
    if (isPipePurchaseLine(line)) {
      if (!isPositiveDecimal(line.raw_bar_length_m || '')) {
        return `第 ${index + 1} 行：请填写大于 0 的每根长度（米）。`;
      }
    } else if (!line.raw_bar_length_m) return '';
    const error = pipeMeterError(line);
    return error ? `第 ${index + 1} 行：${error}` : '';
  }

  function selectedLineError(line: PurchaseLineDraft, index: number): string {
    if (isBatchMode.value && !isPositiveDecimal(effectivePurchaseQuantity(line))) {
      return `第 ${index + 1} 项实际采购数量应大于 0。`;
    }
    const kindError = isWeightLine(line) ? weightLineError(line, index) : meterLineError(line, index);
    if (kindError) return kindError;
    if (line.actual_purchase_quantity && !isPositiveDecimal(line.actual_purchase_quantity)) {
      return `第 ${index + 1} 行实际采购数量应为大于 0、最多 4 位小数的数字。`;
    }
    if (!line.set_pricing && line.unit_price && !isNonNegativeDecimal(line.unit_price)) {
      return `第 ${index + 1} 行采购单价应为大于或等于 0、最多 4 位小数的数字。`;
    }
    return '';
  }

  /** reviewLines 是确认时要逐行核对的全部行，单价为空的跳过 */
  function validateDraft(
    selection = summary.selectedLines.value,
    reviewLines?: PurchaseLineDraft[],
    allowEmpty = false
  ): string {
    const stateError = isBatchMode.value ? batchError(selection, reviewLines, allowEmpty) : sourceStateError();
    if (stateError) return stateError;
    if (!lines.value.length && !allowEmpty) return '当前生产订单没有可保存的采购明细。';
    for (const [index, line] of selection.entries()) {
      const error = selectedLineError(line, index);
      if (error) return error;
    }
    return '';
  }

  function missingFields(line: PurchaseLineDraft): string[] {
    const missing: string[] = [];
    if (!line.supplier_id) missing.push('供应商');
    if (!line.delivery_date) missing.push('采购交期');
    if (!isPositiveDecimal(effectivePurchaseQuantity(line))) {
      missing.push(isWeightLine(line) ? '实际采购重量' : '实际采购数量');
    }
    if (isPipePurchaseLine(line) && isWeightPipeLine(line)) {
      if (!isPositiveDecimal(line.raw_bar_weight_kg || '')) missing.push('每根标准重量');
      if (!line.raw_bar_length_m) missing.push('每根长度');
    }
    if (!line.set_pricing && !isNonNegativeDecimal(line.unit_price)) missing.push('采购单价');
    if (!line.source_unit_text) missing.push('单位');
    return missing;
  }

  function validateConfirmation(
    selection = summary.confirmationLines.value,
    reviewLines = isBatchMode.value ? lines.value : undefined,
    allowEmpty = false
  ): string {
    const draftError = validateDraft(selection, reviewLines, allowEmpty);
    if (draftError) return draftError;
    const selectedCurrency = options.value.currencies.find(item => item.id === form.currencyId);
    if (!selectedCurrency || selectedCurrency.code !== 'CNY') {
      return '系统未找到人民币（CNY）采购币种，请联系管理员检查基础资料。';
    }
    for (const [index, line] of selection.entries()) {
      const missing = missingFields(line);
      // 行号按采购员看到的列表算，跳过的行也占号
      if (missing.length) {
        return `第 ${(reviewLines?.indexOf(line) ?? index) + 1} 行缺少或填写错误：${missing.join('、')}。`;
      }
    }
    return '';
  }

  return { validateDraft, validateConfirmation };
}

export type LineValidation = ReturnType<typeof useLineValidation>;
