export interface ConsumableOption {
  id: string
  name: string
  specification: string
  unit: string
}

export interface ConsumableOptionsResponse {
  data: ConsumableOption[]
  supplier_names: string[]
}

export interface ConsumableStock extends ConsumableOption {
  total_in: string
  total_out: string
  available_quantity: string
}

export interface ConsumableMovement {
  id: string
  direction: 'IN' | 'OUT'
  quantity: string
  supplier_name: string
  unit_price: string | null
  recipient_name: string
  actor_name: string
  created_at: string
  source_reference: string
  source_date: string | null
}

interface ConsumableMovementInput {
  client_request_id: string
  quantity: string
}

export interface ConsumableInboundInput extends ConsumableMovementInput {
  name: string
  specification: string
  unit: string
  supplier_name: string
  unit_price?: string | null
}

export interface ConsumableOutboundInput extends ConsumableMovementInput {
  consumable_id: string
  recipient_name: string
}
