export type FactoryWorkStatus = 'PENDING' | 'IN_PROGRESS' | 'BLOCKED' | 'SUBMITTED' | 'COMPLETED'
export type FactoryWorkAction = 'accept' | 'progress' | 'blocked' | 'submit'

export interface FactoryWork {
  id: string
  number: string
  task_number: string
  title: string
  description: string
  criteria: string
  manager: string
  assignee: string
  assignee_id: string
  priority: 'NORMAL' | 'HIGH' | 'URGENT'
  status: FactoryWorkStatus
  due_at: string
  overdue: boolean
  version: number
  result: string
  blocker: string
  created_at: string
  submitted_at: string | null
  completed_at: string | null
  can_feedback: boolean
  events?: Array<{ action: string; label: string; actor: string; note: string; at: string }>
}
