// 方法文档的简单 Markdown 显示：先转义全部文本，再识别标题、列表、表格、引用、粗体。不支持链接和图片，不会带出任何 HTML。

function escape(text: string): string {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

function inline(text: string): string {
  return escape(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`([^`]+)`/g, '<code>$1</code>')
}

function cells(line: string): string[] {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim())
}

export function stripFrontMatter(text: string): string {
  return text.replace(/^﻿?---\n[\s\S]*?\n---\n/, '')
}

export function renderMarkdown(source: string): string {
  const lines = stripFrontMatter(source).replaceAll('\r\n', '\n').split('\n')
  const out: string[] = []
  let list: 'ul' | 'ol' | null = null
  let paragraph: string[] = []
  const flush = () => {
    if (paragraph.length) out.push(`<p>${paragraph.map(inline).join('<br>')}</p>`)
    paragraph = []
  }
  const closeList = () => {
    if (list) out.push(`</${list}>`)
    list = null
  }
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line)
    const ordered = /^\s*\d+[.、)]\s+(.*)$/.exec(line)
    if (!line.trim()) { flush(); closeList(); continue }
    if (heading) {
      flush(); closeList()
      const level = Math.min(heading[1].length + 1, 5)
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`)
    } else if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      flush(); closeList()
      const head = cells(line).map(cell => `<th>${inline(cell)}</th>`).join('')
      const body: string[] = []
      i += 2
      while (i < lines.length && /^\s*\|/.test(lines[i])) {
        body.push(`<tr>${cells(lines[i]).map(cell => `<td>${inline(cell)}</td>`).join('')}</tr>`)
        i += 1
      }
      i -= 1
      out.push(`<table><thead><tr>${head}</tr></thead><tbody>${body.join('')}</tbody></table>`)
    } else if (bullet || ordered) {
      flush()
      const kind = bullet ? 'ul' : 'ol'
      if (list !== kind) { closeList(); out.push(`<${kind}>`); list = kind }
      out.push(`<li>${inline((bullet || ordered)![1])}</li>`)
    } else if (/^>\s?/.test(line)) {
      flush(); closeList()
      out.push(`<blockquote>${inline(line.replace(/^>\s?/, ''))}</blockquote>`)
    } else if (/^-{3,}$/.test(line.trim())) {
      flush(); closeList(); out.push('<hr>')
    } else {
      closeList(); paragraph.push(line)
    }
  }
  flush(); closeList()
  return out.join('')
}
