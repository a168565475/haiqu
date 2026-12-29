import type { DOMWrapper } from '@vue/test-utils'

/** 测试用：一行在页面上看到的各列文字，合成一格的在它盖住的每一行都算 */
export function shownCells(table: Pick<DOMWrapper<Element>, 'element'>): string[][] {
  const covered: { left: number; text: string }[] = []
  return Array.from(table.element.querySelectorAll('tbody tr')).map(row => {
    const texts: string[] = []
    const cells = Array.from((row as HTMLTableRowElement).cells)
    for (let column = 0; cells.length || covered[column]?.left; column++) {
      if (!covered[column]?.left) {
        const cell = cells.shift()!
        covered[column] = { left: cell.rowSpan, text: cell.textContent!.trim() }
      }
      texts.push(covered[column]!.text)
      covered[column]!.left--
    }
    return texts
  })
}
