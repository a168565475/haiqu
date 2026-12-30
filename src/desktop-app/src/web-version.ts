import { createHash } from 'node:crypto'
import { versionChanged } from './rules'

export async function indexVersion(origin: string): Promise<string | null> {
  try {
    // 用主进程的 fetch，不经过登录用的持久会话，也不跟随登录跳转。
    const response = await fetch(origin + '/index.html', {
      credentials: 'omit', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(15_000)
    })
    if (response.status !== 200 || !/^text\/html(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) {
      await response.body?.cancel()
      return null
    }
    const body = Buffer.from(await response.arrayBuffer())
    if (!body.includes('<div id="app"')) return null
    return createHash('sha256').update(body).digest('hex')
  } catch {
    // 断网不影响已经打开的页面，下轮再查。
    return null
  }
}

interface Page {
  first: string | null
  notify: () => void
}

// 主、子窗口共用轮询，每次整页加载单独记下此页的基准。
export function webVersions(origin: string) {
  const pages = new Set<Page>()
  let timer: NodeJS.Timeout | undefined
  let confirmation: NodeJS.Timeout | undefined

  function remove(page: Page) {
    if (!pages.delete(page) || pages.size) return
    clearInterval(timer)
    clearTimeout(confirmation)
    timer = undefined
  }

  async function check() {
    const current = [...pages]
    const latest = await indexVersion(origin)
    if (!latest) return
    const changed = current.filter(page => {
      if (!pages.has(page)) return false
      page.first ??= latest
      return versionChanged(page.first, latest)
    })
    if (!changed.length) return
    confirmation = setTimeout(async () => {
      if (!changed.some(page => pages.has(page)) || await indexVersion(origin) !== latest) return
      for (const page of changed) {
        if (!pages.has(page)) continue
        remove(page)
        page.notify()
      }
    }, 30_000)
  }

  return function watch(notify: () => void) {
    const page: Page = { first: null, notify }
    pages.add(page)
    void indexVersion(origin).then(first => { page.first = first })
    timer ??= setInterval(check, 10 * 60_000)
    return () => remove(page)
  }
}
