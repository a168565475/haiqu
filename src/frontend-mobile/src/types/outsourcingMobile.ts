export type OutsourcingCraftCode = 'SEWING' | 'SCREEN_PRINTING' | 'POWDER_COATING' | 'EMBROIDERY' | 'CUTTING'

export interface OutsourcingCraftOption {
  id: string
  name: string
  outsourcing_code: OutsourcingCraftCode
}

export interface OutsourcingFactoryOption {
  id: string
  name: string
  crafts?: Array<{ id: string; name: string }>
}

export interface OutsourcingQuantityItem {
  quantity: string
  unit: string
}

export interface SewingProductMember {
  planned_quantities?: OutsourcingQuantityItem[]
  dispatched_quantities?: OutsourcingQuantityItem[]
  returned_quantities?: OutsourcingQuantityItem[]
  receivable_quantities?: OutsourcingQuantityItem[]
  id: string
  order_number: string
  status: string
  product_line_id: string
  schedule_product_id: string | null
  line_number: number
  product_name: string
  product_color_display: string
  etag: string
}

export interface OutsourcingPlanSummary {
  dispatch_progress?: number | string | null
  receipt_progress?: number | string | null
  transferred_quantity?: string
  bom_quantity?: string
  planned_quantity?: string
  dispatched_quantity?: string | null
  received_quantity?: string
  receivable_quantity?: string
  quantity_totals?: Array<{
    unit: string
    bom_quantity: string
    planned_quantity: string
    dispatched_quantity: string
    received_quantity: string
    transferred_quantity?: string
    receivable_quantity?: string
  }>
}

export interface MobileOutsourcingRow {
  id: string
  warehouse_actions?: string[]
  warehouseMode?: boolean
  row_key: string
  record_type: 'ORIGINAL' | 'REWORK' | 'TUBE'
  detail_access: 'REGULAR' | 'METAL' | 'TUBE' | 'CUT_PIECE_PRINTING'
  order_number: string
  production_task_number: string
  status: string
  status_display: string
  is_plan?: boolean
  dispatch_required?: boolean
  delivery_date: string | null
  factory_names: string[]
  product?: {
    product_name?: string
    product_number?: string
    item_number?: string
    color_name?: string
    material?: string
  }
  sewing_group_id?: string | null
  sewing_products?: SewingProductMember[]
  dispatched_quantities: OutsourcingQuantityItem[]
  returned_quantities: OutsourcingQuantityItem[]
  plan_summary?: OutsourcingPlanSummary
}

export interface MobileOutsourcingLine {
  id: string
  legacy_product_id?: string
  component_identity: string
  part_name: string
  factory_id: string
  factory_name: string
  quantity: string
  unit?: string
  specification?: string
  fabric_material?: string
  fabric_color?: string
  dispatched_quantity?: string
  received_quantity?: string
  transferred_quantity?: string
  receivable_quantity?: string
}

export interface MobileTransferredRecord {
  id: string
  order_number: string
  actual_dispatch_date: string
  actor_name: string
  sewing_plan_id: string
  sewing_plan_number: string
  lines: Array<{
    component_identity: string
    part_name: string
    unit: string
    quantity: string
    source_factory_id: string
    source_factory_name: string
    factory_id: string
    factory_name: string
  }>
}

export interface MobileDispatchRecord {
  id: string
  order_number: string
  actual_dispatch_date: string
  actor_name: string
  source_kind: string
  zone_name: string
  total_quantity: string
  lines: Array<{
    component_identity: string
    part_name?: string
    quantity: string
    unit?: string
    factory_name: string
    processor_source?: {
      factory_name: string
      order_number: string
    }
  }>
}

export interface MobileReceiptRecord {
  id: string
  receipt_number: string
  receipt_date: string
  actor_name: string
  warehouse_name?: string
  total_received_quantity?: string
  lines: Array<{
    order_line_id: string
    component_identity?: string
    part_name?: string
    received_quantity: string
    unit?: string
    zone_name: string
    quality_display?: string
  }>
}

export interface LegacyOutsourcingDetail {
  id: string
  order_number: string
  production_task_number: string
  status: string
  craft: {name: string}
  order_date: string | null
  delivery_date: string
  remark: string
  returns: Array<{
    id: string
    return_number: string
    return_date: string
    received_by: string
    zone_name: string
    defective_zone_name: string
    lines: Array<{
      allocation_id: string
      returned_quantity: string
      component: string
      color: string
      unit: string
      quality: 'AVAILABLE' | 'DEFECTIVE'
      quality_display: string
    }>
  }>
  products: Array<{
    id: string
    product: {product_name?: string; color_name?: string; color_code?: string; product_number?: string}
    processing_items: Array<{
      id: string
      part_name: string
      allocations: Array<{id: string; factory_id: string; factory_name: string; allocated_quantity: string; unit: string; returned_quantity: string | null}>
    }>
  }>
}

export interface MobileOutsourcingDetail {
  id: string
  legacy_products?: Array<{id: string; label: string}>
  order_number: string
  task_number: string
  status: string
  etag: string
  is_plan?: boolean
  screen_print_pieces?: boolean
  craft_id?: string
  craft_name: string
  schedule_product_id: string | null
  product_line_id: string
  product_name: string
  product_number: string
  color: string
  specification?: string
  quantity: string
  unit: string
  planned_dispatch_date: string
  expected_return_date: string
  remark: string
  permissions?: {
    can_dispatch?: boolean
    can_cancel?: boolean
    can_receive?: boolean
  }
  sewing_group_id?: string | null
  sewing_products?: SewingProductMember[]
  inputs?: Array<{
    component_identity: string
    part_name: string
    unit: string
    target_quantity: string
    dispatched_quantity: string
    factory_id: string
    factory_name: string
  }>
  plan_options?: { source_kinds: Array<{value: string}> }
  internal_sewing_parts?: Array<{component_identity: string; part_name: string; factory_name: string; quantity: string; unit: string}>
  group_records?: Array<{
    id: string
    record_number: string
    business_date: string
    materials: Array<{id: string; name: string; quantity: string; unit: string; factory_name: string}>
  }>
  lines: MobileOutsourcingLine[]
  plan_summary?: OutsourcingPlanSummary
  dispatch_records?: MobileDispatchRecord[]
  receipt_records?: MobileReceiptRecord[]
  transferred_records?: MobileTransferredRecord[]
}

export interface ProcessorSourcePiece {
  component_identity: string
  part_name: string
  specification: string
  unit: string
  max_quantity: string
  blockers: string[]
  processor_source?: {
    factory_id: string
    factory_name: string
    order_id: string
    order_number: string
    order_line_id: string
    available_quantity: string
  }
}

export interface SewingPickupTarget {
  planId: string
  factoryId: string
  orderNumber: string
  etag: string
  sewingGroupId: string | null
  craftId: string
  scheduleProductId: string
  factoryNames: string[]
  pieces: ProcessorSourcePiece[]
}

export interface ProcessorPickupSubmitInput {
  target: SewingPickupTarget
  clientRequestId: string
  actualDispatchDate: string
  remark: string
  lines: Array<{
    component_identity: string
    quantity: string
    print_order_line_id: string
  }>
}
