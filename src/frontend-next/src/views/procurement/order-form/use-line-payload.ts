import type { PurchaseBatchInput, PurchaseBatchLineInput } from '@/types/purchaseGroup';
import type { PurchaseOrderInput, PurchaseOrderLineInput } from '@/types/purchaseOrder';
import { isWeightLine, isWeightPipeLine } from './line-quantity';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';

/** 提交内容：重量行交公斤，定尺管材只交根数，其他交采购数量 */
export function useLinePayload(state: FormState, quantity: LineQuantity) {
  const { isSampleSource, selectedTask, selectedTaskId, selectedBomId, source, form, lines } = state;
  const { batchSessionId, batchType } = state;
  const { effectivePurchaseQuantity, isPipePurchaseLine } = quantity;

  const barWeight = (line: PurchaseLineDraft) =>
    isWeightPipeLine(line) ? { raw_bar_weight_kg: line.raw_bar_weight_kg || null } : {};

  function orderQuantity(line: PurchaseLineDraft): Partial<PurchaseOrderLineInput> {
    if (isWeightLine(line)) {
      return {
        actual_purchase_quantity: effectivePurchaseQuantity(line) || null,
        ...(isSampleSource.value ? {} : { actual_purchase_weight_kg: effectivePurchaseQuantity(line) }),
        ...barWeight(line)
      };
    }
    if (isPipePurchaseLine(line) || line.raw_bar_length_m) {
      return { actual_purchase_quantity: null, actual_bar_count: line.actual_bar_count };
    }
    return { actual_purchase_quantity: effectivePurchaseQuantity(line) || null };
  }

  function buildPayload(): PurchaseOrderInput {
    return {
      source_type: isSampleSource.value ? 'SAMPLE' : 'PRODUCTION',
      ...(isSampleSource.value
        ? { sample_procurement_request_id: selectedTask.value?.source_id }
        : { production_task_id: selectedTaskId.value, bom_id: selectedBomId.value }),
      source_revision: source.value?.source_revision || '',
      currency_id: form.currencyId || null,
      lines: lines.value.map(line => ({
        ...(isSampleSource.value ? { sample_line_key: line.sample_line_key } : { bom_line_id: line.bom_line_id }),
        supplier_id: line.supplier_id || null,
        delivery_date: line.delivery_date || null,
        actual_purchase_quantity: null,
        ...orderQuantity(line),
        ...(isPipePurchaseLine(line) ? { raw_bar_length_m: line.raw_bar_length_m || null } : {}),
        unit_price: line.unit_price.trim() || null
      }))
    };
  }

  function batchQuantity(line: PurchaseLineDraft): Partial<PurchaseBatchLineInput> {
    if (isWeightLine(line)) {
      const weight = effectivePurchaseQuantity(line);
      return { actual_purchase_quantity: weight, actual_purchase_weight_kg: weight, ...barWeight(line) };
    }
    if (line.raw_bar_length_m) return { actual_bar_count: line.actual_bar_count };
    return { actual_purchase_quantity: effectivePurchaseQuantity(line) };
  }

  function batchContent(selection: PurchaseLineDraft[]): Omit<PurchaseBatchInput, 'request_id'> {
    return {
      ...(batchSessionId.value ? { batch_session_id: batchSessionId.value } : {}),
      batch_type: batchType.value,
      currency_id: form.currencyId,
      lines: selection.map(line => ({
        purchase_group_line_id: line.purchase_group_line_id!,
        supplier_id: line.supplier_id || null,
        delivery_date: line.delivery_date || null,
        ...batchQuantity(line),
        unit_price: line.set_pricing ? null : line.unit_price.trim() || null,
        ...(line.set_pricing ? { set_pricing: line.set_pricing } : {})
      }))
    };
  }

  return { buildPayload, batchContent };
}

export type LinePayload = ReturnType<typeof useLinePayload>;
