const tableInput = ':is(input.el-input__inner, input[inputmode="numeric"], input[inputmode="decimal"]):not([readonly]):not(:disabled), input.el-input__inner[data-table-focus]:not(:disabled)'

function available(input: HTMLInputElement) {
  return input.matches(tableInput) && !input.closest('.el-select, .el-date-editor, [inert], [hidden]')
    && input.checkVisibility?.() !== false
}

/** 每个格子显示在第几列：上面有合并的格子时，和它在本行排第几个不一样 */
function cellColumns(table: HTMLTableElement) {
  const columns = new Map<Element, number>()
  const covered: number[] = []
  for (const row of Array.from(table.rows)) {
    let column = 0
    for (const cell of Array.from(row.cells)) {
      while (covered[column]) column++
      columns.set(cell, column)
      for (let end = column + cell.colSpan; column < end; column++) covered[column] = cell.rowSpan
    }
    covered.forEach((left, index) => { if (left) covered[index] = left - 1 })
  }
  return columns
}

export function inputBelow(current: Element | null) {
  const cell = current?.closest<HTMLTableCellElement>('td, th')
  const rowIndex = cell?.closest('tr')?.rowIndex
  const table = cell?.closest('table')
  if (!cell || !table || rowIndex === undefined) return
  const columns = cellColumns(table)
  for (let index = rowIndex + 1; index < table.rows.length; index++) {
    const row = table.rows[index]!
    const next = Array.from(row.cells).find(item => columns.get(item) === columns.get(cell))?.querySelector<HTMLInputElement>(tableInput)
    if (next && available(next)) return next
  }
}

// 普通表格沿同一列向下。分区表格和多人报工在指定范围内按显示顺序填写。
export function focusTableInputBelow(event: KeyboardEvent, selector?: string, afterGroup?: () => HTMLInputElement | undefined) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const current = event.target
  if (!(current instanceof HTMLInputElement) || !available(current)) return

  let next: HTMLInputElement | undefined
  if (selector) {
    if (!(event.currentTarget instanceof HTMLElement) || !current.matches(selector)) return
    const inputs = Array.from(event.currentTarget.querySelectorAll<HTMLInputElement>(selector)).filter(available)
    const index = inputs.indexOf(current)
    if (index < 0) return
    next = inputs[index + 1] ?? afterGroup?.()
  } else {
    if (!current.closest('td, th')) return
    next = inputBelow(current)
  }

  if (next || event.key === 'Enter' || current.type === 'number') event.preventDefault()
  if (!next) return
  next.focus()
  if (next.hasAttribute('data-table-focus')) next.click()
  else next.select()
}
