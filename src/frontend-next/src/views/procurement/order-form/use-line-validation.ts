import { isNonNegativeDecimal, isPositiveDecimal, isWeightLine, isWeightPipeLine } from './line-quantity';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';

/** 保存草稿和确认采购前的检查，返回空字符串表示通过 */
export function useLineValidation(state: FormState, quantity: LineQuantity) {
  const { lines, options, form, selectedSampleId, source, sourceBlockerMessage } = state;
  const { effectivePurchaseQuantity, isPipePurchaseLine, pipeMeterError } = quantity;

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

  function validateDraft(): string {
    if (!selectedSampleId.value) return '请先选择打样单。';
    if (!source.value?.can_create) return sourceBlockerMessage.value || '这张打样单暂时不能采购。';
    if (!lines.value.length) return '这张打样单没有要采购的明细。';
    for (const [index, line] of lines.value.entries()) {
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
    if (!isNonNegativeDecimal(line.unit_price)) missing.push('采购单价');
    if (!line.source_unit_text) missing.push('单位');
    return missing;
  }

  function validateConfirmation(): string {
    const draftError = validateDraft();
    if (draftError) return draftError;
    const selectedCurrency = options.value.currencies.find(item => item.id === form.currencyId);
    if (!selectedCurrency || selectedCurrency.code !== 'CNY') {
      return '系统未找到人民币（CNY）采购币种，请联系管理员检查基础资料。';
    }
    for (const [index, line] of lines.value.entries()) {
      const missing = missingFields(line);
      if (missing.length) return `第 ${index + 1} 行缺少或填写错误：${missing.join('、')}。`;
    }
    return '';
  }

  return { validateDraft, validateConfirmation };
}

export type LineValidation = ReturnType<typeof useLineValidation>;
