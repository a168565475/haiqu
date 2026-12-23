import { createClientUuid } from '@/utils/clientUuid';
import { wholeTubeQuantity } from '@/utils/tubeOutsourcing';
import type { OutsourcingPlanProductInput, TubeOrderInput } from '@/types/tubeOutsourcing';
import type { EditorGroup } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';
import type { SharedTerms } from './use-shared-terms';

/** 组装提交内容；只交数量大于 0 的行 */
export function usePlanPayload(state: FormState, parts: { catalog: Catalog; lines: PlanLines; terms: SharedTerms }) {
  const { entry, sendDate, remark } = state;
  const { products, craftId } = parts.catalog;
  const { lineDate, preparedGroups } = parts.lines;

  function productInput(group: EditorGroup): OutsourcingPlanProductInput {
    const draft = group.context!;
    const reference = entry.printEntry
      ? { product_line_id: group.id }
      : { schedule_product_id: products.value.find(option => option.id === group.id)!.schedule_product_id! };
    return {
      ...reference,
      source_kind: draft.source_kind,
      source_revision: draft.source_revision,
      lines: group.rows
        .filter(row => (wholeTubeQuantity(row.quantity) || 0) > 0)
        .map(row => ({
          component_identity: row.component_identity,
          quantity: String(wholeTubeQuantity(row.quantity)),
          factory_id: row.factoryId,
          expected_return_date: lineDate(row),
          ...(entry.cutting ? {} : { price_unit: row.priceUnit }),
          unit_price: draft.fees_deferred ? null : row.unitPrice.trim()
        }))
    };
  }

  function buildPayload(): TubeOrderInput {
    const included = preparedGroups.value.map(productInput);
    const latestDate = parts.terms.planEntries.value.reduce((latest, { row }) => {
      const date = lineDate(row);
      return date > latest ? date : latest;
    }, '');
    return {
      is_plan: true,
      client_request_id: createClientUuid(),
      ...included[0]!,
      ...(included.length > 1 ? { products: included } : {}),
      zone_id: null,
      ...(entry.cutting ? { craft_id: craftId.value } : {}),
      planned_dispatch_date: sendDate.value,
      expected_return_date: latestDate,
      remark: remark.value.trim()
    };
  }

  return { buildPayload };
}

export type PlanPayload = ReturnType<typeof usePlanPayload>;
