export type TrainingRole = 'director' | 'approver' | 'warehouse' | 'worker-a' | 'worker-b'
export interface TrainingStep {
  selector: string
  hint: string
  why: string
  text?: string
  event?: 'click' | 'change' | 'input' | 'manual' | 'visible'
  role?: TrainingRole
  path?: string
  success?: { method: string; path: string }
  index?: number
  optional?: boolean
  freeSelectors?: string
  noteBefore?: string
}

export interface TrainingLesson {
  id: string
  title: string
  path: string
  requires?: string[]
  prepareAt?: number
  steps: TrainingStep[]
}

export interface TrainingContext {
  workshop: 'METAL' | 'SEWING' | 'ASSEMBLY'
  taskNumber: string
  csrfCookieName: string
  crafts: string[]
  lessonData: {
    operations: string[]
    schemeNames: string[]
    parts: { name: string }[]
    cuttingParts?: { name: string }[]
    cuttingOperations?: string[]
    cuttingSchemeNames?: string[]
  }
  actors: Record<TrainingRole | 'reporter-c' | 'reporter-d', { userId?: number; employeeId: string; name: string }>
}

declare global {
  interface Window {
    __HQ_TRAINING__?: TrainingContext
    hqGuide?: { register: (content: { lessons: TrainingLesson[] }) => void }
  }
}
