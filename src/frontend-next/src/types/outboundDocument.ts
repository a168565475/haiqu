import type { ProcessingMaterialPair } from './processingMaterial'

export interface OutboundMovement {
  number: string
  product: string
  product_color: string
  quantity: string
  actor: string
  before_quantity?: string
  after_quantity?: string
}

export interface OutboundLine extends ProcessingMaterialPair {
  item_name: string
  specification: string
  color: string
  quantity: string
  unit: string
  warehouse: string
  zone: string
  movements: OutboundMovement[]
  counterparty?: string
  note?: string
  kind?: string
  product?: string
  product_color?: string
  material?: string
  category?: string
  thickness?: string
  spray_color?: string
  stage?: string
}

export interface OutboundDocument {
  number: string
  order_number?: string
  workshop?: string
  lines: OutboundLine[]
  products?: {
    name: string
    specification: string
    color: string
    material: string
    voucher: string
    totals: { quantity: string; unit: string }[]
  }[]
}
