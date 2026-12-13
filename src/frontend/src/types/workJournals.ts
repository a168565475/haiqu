export interface WorkJournal {
  id: string
  submitted_at: number
  template: string
  template_id: string
  author: string
  departments: string[]
  fields: { title: string; text: string }[]
}

export interface JournalPage {
  data: WorkJournal[]
  next_cursor: number | null
}

export interface JournalCycle {
  start: number
  end: number
  submitted: string[]
  missing: string[]
  late: string[]
}
