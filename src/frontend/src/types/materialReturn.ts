export const returnSections = {
  PROFILE: '管材', FABRIC: '布面', HARDWARE: '五金', PLASTIC: '塑料件',
  AUXILIARY: '辅料', PACKAGING: '包材', SEMI: '半成品',
} as const

export interface ReturnTask {
  id: string
  task_number: string
}

export interface ReturnSource {
  issue_scope?: 'PRODUCT' | 'TASK_PACKAGING'
  source_id: string
  source_kind: string
  issue_line_id: string
  issue_number: string
  line_type: 'RAW' | 'SEMI'
  section_code: keyof typeof returnSections
  material_number: string
  material_name: string
  specification: string
  color: string
  unit: string
  warehouse_name: string
  zone_name: string
  issued_quantity: string
  returned_quantity: string
  available_quantity: string
  integer_required: boolean
  workshop_name: string
  product_name: string
  part_name: string
  processing_status: string
}

export interface MaterialReturnRecord {
  id: string
  return_number: string
  task_id: string
  task_number: string
  actor_name: string
  created_at: string
  lines: (ReturnSource & { quantity: string })[]
}

export interface ReturnRegistration {
  task_id: string
  request_id: string
  lines: { source_id: string; quantity: string }[]
}
