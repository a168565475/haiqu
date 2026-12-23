export interface P4Source {
  issue_line_id: string
  source_id: string | null
  issue_number: string
  production_task_id: string
  product_line_id: string
  component_identity: string
  part_name: string
  unit: string
  issued_pieces: number
  completed_pieces: number
  dispatched_pieces: number
  reserved_pieces: number
  unfinished_pieces: number
  unallocated_pieces: number
  available_pieces: number
  remaining_completion_pieces: number
  status: 'OPEN' | 'CLOSED'
  version: number
  bar_count: number
  meters: string
  can_register: boolean
  can_close: boolean
  blockers: string[] | Record<string, string | string[]>
  etag: string | null
  source_snapshot?: Record<string, unknown>
  conversion_snapshot?: Record<string, unknown>
  completions?: Array<{ id: string; good_pieces: number; completion_date: string; actor_name: string; created_at: string }>
  closure?: { remark: string; quantities: Record<string, unknown>; actor_name: string; created_at: string } | null
}
