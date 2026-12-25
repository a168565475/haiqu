import type { PurchaseOrderInput, PurchaseOrderLineInput } from '@/types/purchaseOrder';
import { isWeightLine, isWeightPipeLine } from './line-quantity';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';

/** 提交内容：重量行交公斤，米制管材交根数和每根长度，其他交采购数量 */
export function useLinePayload(state: FormState, quantity: LineQuantity) {
  const { selectedSample, source, form, lines } = state;
  const { effectivePurchaseQuantity, isPipePurchaseLine } = quantity;

  function orderQuantity(line: PurchaseLineDraft): Partial<PurchaseOrderLineInput> {
    if (isWeightLine(line)) {
      return {
        actual_purchase_quantity: effectivePurchaseQuantity(line) || null,
        ...(isWeightPipeLine(line) ? { raw_bar_weight_kg: line.raw_bar_weight_kg || null } : {})
      };
    }
    if (isPipePurchaseLine(line) || line.raw_bar_length_m) {
      return { actual_purchase_quantity: null, actual_bar_count: line.actual_bar_count };
    }
    return { actual_purchase_quantity: effectivePurchaseQuantity(line) || null };
  }

  function buildPayload(): PurchaseOrderInput {
    return {
      source_type: 'SAMPLE',
      sample_procurement_request_id: selectedSample.value?.source_id,
      source_revision: source.value?.source_revision || '',
      currency_id: form.currencyId || null,
      lines: lines.value.map(line => ({
        sample_line_key: line.sample_line_key,
        supplier_id: line.supplier_id || null,
        delivery_date: line.delivery_date || null,
        actual_purchase_quantity: null,
        ...orderQuantity(line),
        ...(isPipePurchaseLine(line) ? { raw_bar_length_m: line.raw_bar_length_m || null } : {}),
        unit_price: line.unit_price.trim() || null
      }))
    };
  }

  return { buildPayload };
}

export type LinePayload = ReturnType<typeof useLinePayload>;
