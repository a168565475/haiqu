// 依据的「来源」可能是几个网址加知识库页名，用「；」「;」或空格隔开：网址做成链接，其余原样显示。

export interface SourcePart {
  text: string
  url?: string
}

export function splitSource(source: string): SourcePart[] {
  const parts: SourcePart[] = []
  for (const piece of source.split(/\s*[；;]\s*/)) {
    const tokens = piece.split(/(https?:\/\/[^\s，,；;]+)/)
    for (const token of tokens) {
      const text = token.trim()
      if (!text) continue
      if (/^https?:\/\//.test(text)) {
        let label = text
        try {
          label = new URL(text).hostname.replace(/^www\./, '')
        } catch {
          /* 保留原文 */
        }
        parts.push({ text: label, url: text })
      } else {
        parts.push({ text })
      }
    }
  }
  return parts
}
