import { describe, expect, it } from 'vitest'

import { renderMarkdown } from './assistantMarkdown'

describe('renderMarkdown', () => {
  it('escapes html and scripts', () => {
    const html = renderMarkdown('<script>alert(1)</script> **粗** <img src=x onerror=alert(1)>')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('<img')
    expect(html).toContain('&lt;script&gt;')
    expect(html).toContain('<strong>粗</strong>')
  })

  it('renders headings, lists, tables and drops front matter', () => {
    const html = renderMarkdown('---\nid: X\n---\n# 标题\n\n- 一\n- 二\n\n1. 甲\n\n| 列 | 值 |\n|---|---|\n| a | <b> |\n\n> 引用')
    expect(html).not.toContain('id: X')
    expect(html).toContain('<h2>标题</h2>')
    expect(html).toContain('<ul><li>一</li><li>二</li></ul>')
    expect(html).toContain('<ol><li>甲</li></ol>')
    expect(html).toContain('<th>列</th>')
    expect(html).toContain('<td>&lt;b&gt;</td>')
    expect(html).toContain('<blockquote>引用</blockquote>')
  })
})
