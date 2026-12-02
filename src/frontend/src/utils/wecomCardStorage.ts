import type { CardSnapshot } from '@/types/wecomWorkbench'

export const storageKey = 'haiqu.wecom.workbench.v1'
export type Entry = { owner: string; card: string; at: number; value: CardSnapshot }

export function readEntry(): Entry | null {
  try {
    const item = JSON.parse(localStorage.getItem(storageKey) || 'null')
    if (!item || typeof item.owner !== 'string' || typeof item.card !== 'string'
      || !Number.isSafeInteger(item.at) || item.at <= 0 || item.at > Date.now()
      || !Array.isArray(item.value?.counts) || item.value.counts.length > 3
      || !item.value.counts.every((n: unknown) => n === null || (typeof n === 'number' && Number.isSafeInteger(n) && n >= 0))) return null
    const p = item.value.priority
    if (p && (!['purchase', 'issue', 'inbound', 'dispatch', 'returns'].includes(p.queue)
      || ![p.id, p.kind, p.title, p.number].every(v => typeof v === 'string'))) return null
    return item
  } catch (cause) {
    if (cause instanceof SyntaxError || cause instanceof DOMException) return null
    throw cause
  }
}

export function clearWorkbenchCardCache() {
  try { localStorage.removeItem(storageKey) }
  catch (cause) { if (!(cause instanceof DOMException)) throw cause }
}

