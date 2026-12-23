import { computed } from 'vue';
import { pipeMeters, pipeRootsFromMeters, samplePipeSuggestedWeight } from '@/utils/pipeQuantities';
import { formatScaled, scaledProduct } from '../purchaseAmounts';
import { isExplicitZeroPrice } from '../purchaseSetPricing';
import { isWeightGroupLine } from './group-lines';
import {
  formatSuggestedQuantity,
  isNonNegativeDecimal,
  isPositiveDecimal,
  isWeightLine,
  isWeightPipeLine,
  remainingForBatch,
  setPipePurchaseMeters
} from './line-quantity';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';

/** 单行的采购数量、单价单位和金额 */
export function useLineQuantity(state: FormState) {
  const { isSampleSource, isBatchMode, lines, group } = state;

  /** 样品管材来源保留米需求；新采购按手填的单根参数预算 KG，旧米单保留原输入。 */
  function isPipePurchaseLine(line: PurchaseLineDraft): boolean {
    return isSampleSource.value && line.section_type === 'PROFILE';
  }

  const isMeterLine = (line: PurchaseLineDraft) => isPipePurchaseLine(line) || Boolean(line.raw_bar_length_m);

  function weightSuggestedQuantity(line: PurchaseLineDraft): string {
    if (isPipePurchaseLine(line) && line.calculation_snapshot?.schema_version === 4) {
      return samplePipeSuggestedWeight(
        line.calculation_snapshot.shortage_meters,
        line.raw_bar_length_m,
        line.raw_bar_weight_kg
      );
    }
    return (
      line.suggested_purchase_weight_kg ||
      (isWeightLine(line) ? line.required_quantity || line.source_quantity_text : '') ||
      '—'
    );
  }

  function purchasePriceUnit(line: PurchaseLineDraft): string {
    if (isWeightLine(line)) return '元/kg';
    if (isMeterLine(line)) return '元/米';
    return line.source_unit_text ? `元/${line.source_unit_text}` : '元';
  }

  const pipePricingText = computed(() =>
    [
      lines.value.some(isWeightLine) ? '重量物料金额＝采购重量 × 元/kg 单价' : '',
      lines.value.some(line => !isWeightLine(line) && isMeterLine(line)) ? '米制管材金额＝采购米数 × 元/米 单价' : '',
      '其他物料按采购数量计价'
    ]
      .filter(Boolean)
      .join('；')
  );

  function defaultPurchaseQuantity(line: PurchaseLineDraft): string {
    if (isWeightLine(line)) return weightSuggestedQuantity(line) || '';
    if (line.quantity_parse_status !== 'READY' || !line.required_quantity) return '';
    const quantity = formatSuggestedQuantity(line.required_quantity);
    return isPositiveDecimal(quantity) ? quantity : '';
  }

  /** 实际计入采购的数量：重量行是公斤，管材是米，其他是采购单位 */
  function effectivePurchaseQuantity(line: PurchaseLineDraft): string {
    const filled = line.actual_purchase_quantity.trim();
    if (isWeightLine(line)) return filled;
    if (isMeterLine(line)) return filled || pipeMeters(line.actual_bar_count, line.raw_bar_length_m || '');
    return filled || (isBatchMode.value ? '' : defaultPurchaseQuantity(line));
  }

  function pipeQuantitySummary(line: PurchaseLineDraft): string {
    const meters = effectivePurchaseQuantity(line);
    return meters ? `${formatSuggestedQuantity(meters)}米` : '米';
  }

  function setPipeLength(line: PurchaseLineDraft, value: string): void {
    const meters = effectivePurchaseQuantity(line);
    line.raw_bar_length_m = value;
    setPipePurchaseMeters(line, meters);
  }

  function pipeMeterError(line: PurchaseLineDraft, allowZero = false): string {
    const meters = effectivePurchaseQuantity(line);
    if (!(allowZero ? isNonNegativeDecimal(meters) : isPositiveDecimal(meters))) {
      return '实际采购米数应为大于 0、最多 4 位小数的数字。';
    }
    if (!pipeRootsFromMeters(meters, line.raw_bar_length_m)) {
      return '实际采购米数必须为每根长度的整数倍，请核对数量。';
    }
    return '';
  }

  /** 套餐只在发起行计一次价，其余部件为零 */
  function pricedAmount(line: PurchaseLineDraft): bigint | null {
    const set = line.set_pricing;
    if (set) {
      return set.anchor_id === line.purchase_group_line_id ? scaledProduct(String(set.quantity), set.unit_price) : 0n;
    }
    return scaledProduct(effectivePurchaseQuantity(line), line.unit_price);
  }

  function lineAmount(line: PurchaseLineDraft): string {
    if (
      isBatchMode.value &&
      !line.set_pricing &&
      (isExplicitZeroPrice(line.unit_price) || isExplicitZeroPrice(effectivePurchaseQuantity(line)))
    ) {
      return '本批不买';
    }
    if (line.set_pricing && line.set_pricing.anchor_id !== line.purchase_group_line_id) return '—';
    const amount = pricedAmount(line);
    return amount === null ? '—' : formatScaled(amount);
  }

  function isLineComplete(line: PurchaseLineDraft): boolean {
    const samplePipeReady =
      !isPipePurchaseLine(line) ||
      !isWeightPipeLine(line) ||
      Boolean(
        samplePipeSuggestedWeight(
          line.calculation_snapshot?.shortage_meters,
          line.raw_bar_length_m,
          line.raw_bar_weight_kg
        )
      );
    return Boolean(
      line.supplier_id &&
      line.delivery_date &&
      isPositiveDecimal(effectivePurchaseQuantity(line)) &&
      samplePipeReady &&
      (line.set_pricing || isNonNegativeDecimal(line.unit_price))
    );
  }

  const batchRemainingQuantities = computed(
    () =>
      new Map(
        (group.value?.progress.lines || []).map((line): [string, { primary: string; detail: string }] => {
          const snapshot = line.source_snapshot;
          const isWeight = isWeightGroupLine(line);
          const isPipe = snapshot.section_type_snapshot === 'PROFILE';
          const plainUnit = line.source_unit_text || '单位未识别';
          if (isWeight) {
            const weight = remainingForBatch(line, snapshot.suggested_purchase_weight_kg || line.required_quantity);
            return [line.id, { primary: weight === null ? '重量待核对' : `${weight} kg`, detail: '' }];
          }
          if (isPipe) {
            const meters = remainingForBatch(line, snapshot.suggested_purchase_meters);
            return [line.id, { primary: meters === null ? '米数待核对' : `${meters} 米`, detail: '' }];
          }
          return [line.id, { primary: remainingForBatch(line, line.required_quantity) ?? '待核对', detail: plainUnit }];
        })
      )
  );

  return {
    isPipePurchaseLine,
    weightSuggestedQuantity,
    purchasePriceUnit,
    pipePricingText,
    defaultPurchaseQuantity,
    effectivePurchaseQuantity,
    pipeQuantitySummary,
    setPipeLength,
    pipeMeterError,
    pricedAmount,
    lineAmount,
    isLineComplete,
    batchRemainingQuantities
  };
}

export type LineQuantity = ReturnType<typeof useLineQuantity>;
