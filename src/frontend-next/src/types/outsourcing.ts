import type { PageMeta } from './referenceData'

export type FactoryStatus = 'ACTIVE' | 'DISABLED'

export interface OutsourcingCraftOption {
  id: string
  name: string
  outsourcing_code?: 'SEWING' | 'CUTTING' | 'POWDER_COATING' | 'EMBROIDERY' | 'SCREEN_PRINTING'
}

export interface OutsourcingFactory {
  id: string
  factory_number: string
  name: string
  crafts: OutsourcingCraftOption[]
  processing_type: string
  estimated_output: string | null
  estimated_output_unit: string
  estimated_output_period: string
  contact_name: string
  contact_phone: string
  address: string
  remark: string
  payment_cycle: 'MONTHLY' | 'THREE_MONTHS' | ''
  payment_cycle_display: string
  status: FactoryStatus
  status_display: string
  version: number
  created_at: string
  updated_at: string
}

export interface OutsourcingFactoryInput {
  craft_ids: string[]
  name: string
  processing_type: string
  estimated_output: string | null
  estimated_output_unit: string
  estimated_output_period: string
  contact_name: string
  contact_phone: string
  address: string
  remark: string
  payment_cycle: OutsourcingFactory['payment_cycle']
}

export interface OutsourcingFactoryOption {
  id: string
  name: string
  remark?: string
  crafts: OutsourcingCraftOption[]
}

export interface Paginated<T> {
  data: T[]
  meta: PageMeta
}

export interface VersionedFactory {
  data: OutsourcingFactory
  etag: string
}

export interface OutsourcingConversion {
  schema_version: number
  kind: 'PIPE' | 'FABRIC' | 'OTHER'
  quantity_basis?: 'OUTPUT_SETS'
  raw_input_unit?: string
  pieces_per_bar?: number
  raw_bar_length_m?: string
  cutting_length_mm?: number
  fabric_meters_per_set?: string
  material_line_id?: string
  raw_material_id?: string
}
