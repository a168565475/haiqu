import type {
  LegacyPackagePricingInput,
  PurchasePayableLine,
  PurchasePayablePricingInput
} from '@/types/financePurchasePayables';
import { isPositive, numberText, priceUnit } from './payable-display';

export type PricingLine = PurchasePayablePricingInput['lines'][number];
type PricingFields = PricingLine & Pick<PurchasePayablePricingInput, 'short_delivery_reference'>;
/** 一行正在填写的核价；defaultUnitPrice 是带出的采购单价，留空时按它提交 */
export type PricingDraft = PricingFields & { defaultUnitPrice: string };

const pricingDecimal = /^(?:\d{1,14}(?:\.\d{0,4})?|\.\d{1,4})$/;
export const isPositivePrice = (price: string) => pricingDecimal.test(price) && isPositive(price);

export function hasSettlementQuantity(line: PurchasePayableLine) {
  if (line.package) return isPositive(line.package.order_quantity);
  return isPositive(line.quantity_review ? line.quantity_review.accepted_option : line.settlement_quantity);
}

/** 服务器上已保存的核价内容 */
export function pricingLine(line: PurchasePayableLine): PricingFields {
  const review = line.quantity_review;
  const basis = review?.settlement_basis;
  return {
    line_id: line.line_id,
    unit_price: line.unit_price ?? '',
    price_unit_text: priceUnit(line) || '',
    price_source: line.price_source || '',
    price_remark: line.price_remark || line.price_confirmation_remark || '',
    ...(line.package?.can_close_short ? { short_delivery_reference: line.package.short_delivery_reference } : {}),
    ...(review?.selection_required && basis && basis !== 'MATCHED'
      ? { settlement_basis: basis, selection_quantity: review.selection_quantity }
      : {})
  };
}

export function pricingDraft(fields: PricingFields, reference: string | null | undefined): PricingDraft {
  const referencePrice = isPositivePrice(reference ?? '') ? (reference ?? '') : '';
  const defaultUnitPrice = numberText(fields.unit_price || referencePrice);
  return { ...fields, unit_price: defaultUnitPrice, defaultUnitPrice };
}

export const draftUnitPrice = (draft: PricingDraft) => draft.unit_price.trim() || draft.defaultUnitPrice;

export const basisChanged = (draft: PricingDraft, previous: PricingFields) =>
  draft.settlement_basis !== previous.settlement_basis ||
  numberText(draft.selection_quantity?.trim()) !== numberText(previous.selection_quantity);

export const pricingChanged = (draft: PricingDraft, previous: PricingFields) =>
  numberText(draftUnitPrice(draft)) !== numberText(previous.unit_price) ||
  basisChanged(draft, previous) ||
  draft.short_delivery_reference?.trim() !== previous.short_delivery_reference?.trim();

export const hasLegacyPriceChanges = (draft: PricingDraft) =>
  Boolean(draftUnitPrice(draft) || draft.settlement_basis || draft.short_delivery_reference?.trim());

const priceIssue = (draft: PricingDraft, name: string) =>
  isPositivePrice(draftUnitPrice(draft)) ? '' : `${name}：请输入大于零且最多四位小数的核定单价。`;

/** 旧套餐核价：约定套数必须是整数 */
export function legacyIssue(draft: PricingDraft, name: string) {
  const issue = priceIssue(draft, name);
  if (issue) return issue;
  const quantity = draft.selection_quantity?.trim() ?? '';
  return draft.settlement_basis && !/^\d+$/.test(quantity) ? `${name}：请填写整数套数。` : '';
}

export function lineDraftIssue(draft: PricingDraft, line: PurchasePayableLine, name: string) {
  const issue = priceIssue(draft, name);
  if (issue) return issue;
  const changed = basisChanged(draft, pricingLine(line)) && draft.settlement_basis;
  return changed && !pricingDecimal.test(draft.selection_quantity?.trim() ?? '') ? `${name}：请填写结算数量。` : '';
}

export function legacyInput(draft: PricingDraft, anchorId: string): LegacyPackagePricingInput {
  return {
    package_anchor_id: anchorId,
    short_delivery_reference: draft.short_delivery_reference?.trim() || undefined,
    lines: [
      {
        line_id: draft.line_id,
        unit_price: draftUnitPrice(draft),
        price_unit_text: '套',
        ...(draft.settlement_basis
          ? { settlement_basis: draft.settlement_basis, selection_quantity: draft.selection_quantity?.trim() }
          : {})
      }
    ]
  };
}

export function lineInput(draft: PricingDraft, line: PurchasePayableLine): PricingLine {
  return {
    line_id: draft.line_id,
    unit_price: draftUnitPrice(draft),
    price_unit_text: draft.price_unit_text,
    price_source: draft.price_source,
    price_remark: draft.price_remark,
    tax_mode: line.tax_mode,
    freight_mode: line.freight_mode,
    ...(basisChanged(draft, pricingLine(line)) && draft.settlement_basis
      ? { settlement_basis: draft.settlement_basis, selection_quantity: draft.selection_quantity?.trim() }
      : {})
  };
}
