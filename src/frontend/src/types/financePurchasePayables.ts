import type { PageMeta } from './referenceData'
import type { MaterialAttributeSnapshot } from './purchaseOrder'
import type { MaterialSelectionSnapshot } from './materialCatalog'
import type { MaterialStockRecordSection } from './materialStockRecords'

export type PurchasePayableStatus = 'WAITING_PRICE' | 'WAITING_FINANCE_CONFIRM' | 'WAITING_PAYMENT' | 'PARTIALLY_PAID' | 'PAID' | 'VOID'
export type PayableSettlementChoice = 'ORDER' | 'ACCEPTED' | 'AGREED'

export interface PayableQuantityReview {
  order_quantity: string | null
  expected_quantity: string | null
  received_quantity: string | null
  return_quantity: string | null
  accepted_quantity: string | null
  accepted_option: string | null
  previously_settled_quantity: string | null
  order_limit: string | null
  difference_quantity: string | null
  selection_quantity: string | null
  settlement_basis: PayableSettlementChoice | 'MATCHED' | ''
  receipt_unit: string
  by_roots: boolean
  multiple_batches: boolean
  quantity_known: boolean
  selection_required: boolean
}

export interface PayableReceiptSource {
  id: string
  zone: string
  location: string
  received_quantity: string | null
  return_quantity: string | null
  accepted_quantity: string | null
  unit: string
}

interface PackageReceiptBatch {
  inbound_id: string
  inbound_number: string
  inbound_date: string
  received_quantity: string | null
  return_quantity: string | null
  accepted_quantity: string | null
  unit: string
}

export interface PayablePackageComponent {
  id: string
  name: string
  specification: string
  color: string
  order_quantity: string | null
  received_quantity: string | null
  return_quantity: string | null
  accepted_quantity: string | null
  missing_quantity: string | null
  unit: string
  batches: PackageReceiptBatch[]
}

export interface PayablePackage {
  whole_order?: boolean
  state: 'NEEDS_REVIEW' | 'WAITING_COMPONENTS' | 'WAITING_QUALITY' | 'READY'
  order_quantity: string | null
  reference_unit_price: string | null
  completed_receipt_date: string | null
  settlement_month: string | null
  can_close_short: boolean
  full_order_received: boolean
  short_delivery_reference: string
  purchase_completion: { order_number: string; confirmed_by: string; confirmed_at: string; remark: string } | null
  historical_payable: boolean
  components: PayablePackageComponent[]
}

export interface PurchasePayablePerson {
  id: string
  code?: string
  name: string
}

export interface PurchasePayableLine {
  id?: string
  line_id: string
  inbound_line_id?: string | null
  material_inbound_line_id?: string | null
  purchase_order_line_id?: string | null
  purchase_order_number?: string
  inbound_number?: string
  supplier_number?: string
  supplier_name?: string
  material?: string
  material_snapshot?: string
  specification?: string
  specification_snapshot?: string
  part_name?: string
  part_name_snapshot?: string
  material_attributes?: Record<string, unknown>
  material_attributes_snapshot?: Record<string, unknown>
  accepted_quantity: string
  settlement_quantity: string | null
  production_task_number: string
  color: string
  quantity_review: PayableQuantityReview | null
  receipt_sources: PayableReceiptSource[]
  package: PayablePackage | null
  legacy_package: boolean
  accepted_unit?: string
  source_unit_text_snapshot?: string
  accepted_bar_count?: number | null
  receipt_bar_counts?: { received: number; returned: number } | null
  received_quantity?: string | null
  return_quantity?: string | null
  received_weight_kg?: string | null
  accepted_weight_kg?: string | null
  return_weight_kg?: string | null
  reference_unit_price?: string | null
  reference_amount?: string | null
  unit_price: string | null
  price_unit?: string | null
  price_unit_text?: string
  currency_code?: string | null
  currency_code_snapshot?: string | null
  amount: string | null
  price_source: string | null
  price_confirmation_remark?: string
  price_remark?: string
  price_confirmed_by?: PurchasePayablePerson | null
  price_confirmed_by_name?: string
  price_confirmed_at: string | null
  tax_mode?: string | null
  freight_mode?: string | null
  blocked_reason?: string | null
}

export interface PurchasePayable {
  id: string
  number: string
  status: PurchasePayableStatus
  status_display?: string
  supplier?: PurchasePayablePerson | null
  supplier_number?: string
  supplier_name?: string
  supplier_number_snapshot?: string
  supplier_name_snapshot?: string
  purchase_order_id?: string | null
  purchase_order_number?: string
  purchase_order_number_snapshot?: string
  material_inbound_id?: string
  inbound_id?: string
  inbound_number?: string
  inbound_number_snapshot?: string
  inbound_date?: string
  payment_term_id: string | null
  payment_term_months: number | null
  due_month: string | null
  currency_code?: string | null
  currency_code_snapshot?: string | null
  amount: string | null
  price_complete: boolean
  tax_mode: string | null
  freight_mode: string | null
  blocked_reason: string | null
  created_at: string
  updated_at: string
  confirmed_at: string | null
  confirmed_by: PurchasePayablePerson | null
  void_reason?: string
  voided_at: string | null
  etag: string
  can_price: boolean
  can_sync_packages: boolean
  can_confirm: boolean
  can_void: boolean
  lines: PurchasePayableLine[]
}

export interface PurchasePayableQuery {
  q?: string
  status?: PurchasePayableStatus
  supplier_id?: string
  inbound_date_from?: string
  inbound_date_to?: string
  page: number
  page_size: number
}

export interface PurchasePayableLineQuery extends Omit<PurchasePayableQuery, 'status'> {
  status?: PurchasePayableStatus | 'WAITING_REVIEW'
  payable_id?: string
  material_section?: MaterialStockRecordSection
}

export interface PurchasePayablePage {
  data: PurchasePayable[]
  meta: PageMeta
}

export interface PayablePurchaseMaterial {
  part_name_snapshot?: string
  material_snapshot?: string
  specification_snapshot?: string
  section_type_snapshot?: string
  section_title_snapshot?: string
  category_snapshot?: string
  material_attributes_snapshot?: MaterialAttributeSnapshot
  material_selection_snapshot?: MaterialSelectionSnapshot | Record<string, never>
}

export interface PayableListPackageComponent extends PayablePackageComponent {
  purchase_material: PayablePurchaseMaterial | null
}

export interface PurchasePayableListLine extends PurchasePayableLine {
  purchase_material?: PayablePurchaseMaterial
  package_summary: {
    /** 包材按整单一口价：只有一样料，到齐才付，只付一次 */
    whole_order?: boolean
    name: string
    anchor_component_id: string
    order_quantity: string | null
    reference_unit_price: string | null
    reference_amount: string | null
    components: PayableListPackageComponent[]
    full_components?: PayableListPackageComponent[]
    legacy_pricing?: {
      state: PayablePackage['state']
      has_difference: boolean
      can_close_short: boolean
    }
  } | null
  payable_id: string
  payable_number: string
  supplier_id: string | null
  supplier_name: string
  inbound_number: string
  purchase_order_number: string
  inbound_date: string
  material: string
  specification: string
  source_unit_text_snapshot: string
  status: PurchasePayableStatus
  payment_status?: PurchasePayableStatus
  paid_amount?: string
  remaining_amount?: string
  status_display: string
  covered_by_opening?: boolean
}

export interface PurchasePayableLinePage {
  data: PurchasePayableListLine[]
  meta: PageMeta
  status_counts?: Record<PurchasePayableStatus, number>
}

export interface PurchasePayableFilterOptions {
  suppliers: Array<{ id: string; name: string; number: string }>
  material_sections: Array<{ key: MaterialStockRecordSection; label: string }>
}

export interface PurchasePayablePricingInput {
  tax_mode?: string | null
  freight_mode?: string | null
  short_delivery_reference?: string
  sync_packages?: boolean
  confirm?: boolean
  lines: Array<{
    line_id: string
    unit_price: string
    price_unit_text: string
    price_source?: string
    price_confirmed_by_name?: string
    price_remark?: string
    tax_mode?: string | null
    freight_mode?: string | null
    settlement_basis?: PayableSettlementChoice | null
    selection_quantity?: string | null
  }>
}

export interface LegacyPackagePricingInput extends PurchasePayablePricingInput {
  package_anchor_id: string
}
