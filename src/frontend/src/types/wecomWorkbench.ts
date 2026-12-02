export interface CardPriority {
  id: string
  kind: string
  queue: import('./warehouseWorkbench').WarehouseQueue
  title: string
  number: string
  detailFailed: boolean
}

export interface CardSnapshot {
  counts: (number | null)[]
  priority?: CardPriority
}

export interface CardRecord {
  title: string
  detail: string
}

export interface PowderCoatingReminderRow {
  task_number: string
  factory_name: string
  part_name: string
  reminder: Pick<import('./deliveryReminders').DeliveryReminder, 'due'>
}

export interface CardRecords {
  rows: CardRecord[]
  total: number
  hasNext: boolean
}
