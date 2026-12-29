import { expect, it } from 'vitest'
import { textSpans } from './mergedCells'
import { inputBelow } from './tableInputFocus'

it('上下写的一样合成一格，没写清楚的不算；左边还分着才画括号', () => {
  const rows = [['铁', '黑'], ['铁', '黑'], ['铝', '黑'], ['—', '—'], ['—', '—']]
  const spans = textSpans(rows, [null, ['material', row => row[0]!], ['color', row => row[1]!]])
  expect(spans.map(row => row.material!.size)).toEqual([2, 0, 1, 1, 1])
  expect(spans.map(row => row.color!.size)).toEqual([3, 0, 0, 1, 1])
  expect([spans[0]!.material!.brace, spans[0]!.color!.brace]).toEqual([true, true])
  const same = textSpans(rows.slice(0, 2), [['material', row => row[0]!], ['color', row => row[1]!]])
  expect([same[0]!.material!.brace, same[0]!.color!.brace]).toEqual([false, false])
})

it('前面有合并的格子时，回车仍跳到同一列的下一行', () => {
  const box = (id: string) => `<td><input id="${id}" class="el-input__inner"></td>`
  document.body.innerHTML = `<table><thead><tr><th>材质</th><th>数量</th><th>单价</th></tr></thead><tbody>
    <tr><td rowspan="2">铁</td>${box('a1')}${box('a2')}</tr><tr>${box('b1')}${box('b2')}</tr>
    <tr><td>铝</td>${box('c1')}${box('c2')}</tr></tbody></table>`
  const below = (id: string) => inputBelow(document.getElementById(id))?.id
  expect([below('a1'), below('b1'), below('a2'), below('b2'), below('c2')]).toEqual(['b1', 'c1', 'b2', 'c2', undefined])
  document.body.innerHTML = ''
})
