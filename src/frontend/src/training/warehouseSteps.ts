export interface GuideStep {
  hint: string
  why: string
  selector: string
  freeSelectors?: string
  reopenSelector?: string
  noteBefore?: string
  text?: string
  event?: 'click' | 'input' | 'change' | 'manual' | 'visible'
  path?: string
  role?: 'director' | 'approver' | 'warehouse' | 'worker-a' | 'worker-b'
  success?: { method: string; path: string }
}

export const click = (selector: string, hint: string, why: string, text?: string): GuideStep => ({ selector, hint, why, text })
export const input = (selector: string, hint: string, why: string): GuideStep => ({ selector, hint, why, event: 'input' })
export const save = (selector: string, hint: string, why: string, path: string, text?: string, method = 'POST'): GuideStep =>
  ({ selector, text, hint, why, success: { method, path } })
export const option = (hint: string, why: string, text?: string) => click('.el-select-dropdown__item:not(.is-disabled)', hint, why, text)
export const select = (label: string, hint: string, why: string) =>
  click(`.el-select__wrapper:has([aria-label="${label}"])`, hint, why)
export const taskAttr = (taskNumber: string) => `[data-task-number=${JSON.stringify(taskNumber)}]`

