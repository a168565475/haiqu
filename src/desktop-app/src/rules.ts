export const DEFAULT_URL = 'http://127.0.0.1:8080'

function address(text: unknown): URL | null {
  if (typeof text !== 'string' || /[\u0000-\u001f\\]/.test(text)) return null
  try {
    return new URL(text)
  } catch {
    return null
  }
}

export function parseErpUrl(text: unknown): string {
  const url = address(text)
  // URL 也会把 127.1、纯数字等解释为环回地址，配置只认这两个明确的名字。
  if (url && !url.username && !url.password && typeof text === 'string' &&
      (/^https:\/\/[^/]/i.test(text) ||
       /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?(?:[/?#]|$)/i.test(text))) {
    return url.origin
  }
  throw new Error('ERP_URL 请用 HTTPS，或本机的 http://127.0.0.1、http://localhost')
}

export function isErpUrl(text: string, origin: string): boolean {
  const url = address(text)
  return !!url && ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && url.origin === origin
}

export function navigationFor(text: string, origin: string) {
  if (isErpUrl(text, origin)) return 'stay'
  const url = address(text)
  if (!url) return 'deny'
  if (url.protocol === 'https:') {
    const login = ['https://login.work.weixin.qq.com', 'https://open.work.weixin.qq.com']
    return !url.username && !url.password && login.includes(url.origin) ? 'stay' : 'external'
  }
  return url.protocol === 'wxwork:' ? 'external' : 'deny'
}

export function canOpenChild(text: string, opener: string, origin: string): boolean {
  if (isErpUrl(text, origin)) return true
  const url = address(text)
  return !!url && url.protocol === 'blob:' && url.origin === origin &&
    text.startsWith('blob:' + origin + '/') && isErpUrl(opener, origin)
}

interface Frame { url: string }
interface Sender { mainFrame: Frame }

export function trustedFrame(
  event: { sender: Sender, senderFrame: Frame | null },
  expected: Sender | undefined,
  accepts: (url: string) => boolean
): boolean {
  const frame = event.senderFrame
  return !!expected && event.sender === expected && !!frame &&
    frame === expected.mainFrame && accepts(frame.url)
}

export interface Rectangle { x: number, y: number, width: number, height: number }

export function windowBounds(saved: unknown, displays: Rectangle[]): Rectangle | null {
  if (!saved || typeof saved !== 'object') return null
  const { x, y, width, height } = saved as Rectangle
  if (![x, y, width, height].every(Number.isSafeInteger) ||
      width < 100 || height < 50 || width > 32768 || height > 32768) return null
  // 至少留一段能拖动的标题栏。多屏坐标可以为负。
  const visible = displays.some(area =>
    Math.min(x + width, area.x + area.width) - Math.max(x, area.x) >= 100 &&
    y >= area.y && y + 30 <= area.y + area.height)
  return visible ? { x, y, width, height } : null
}

// 主窗口留到最后。只有正在等的子窗口确实关闭了，才继续退出。
export function exitController() {
  let closingChild: number | undefined
  let quitting = false
  let endingSession = false
  return {
    get endingSession() { return endingSession },
    endSession() { endingSession = true },
    hideOnClose() { return !quitting && !endingSession },
    request(child: number | undefined) {
      if (endingSession) return 'quit'
      if (closingChild !== undefined) return 'wait'
      if (child !== undefined) {
        closingChild = child
        return 'close-child'
      }
      quitting = true
      return 'quit'
    },
    childClosed(id: number) {
      if (closingChild !== id) return false
      closingChild = undefined
      return true
    },
    stay() {
      closingChild = undefined
      quitting = false
    }
  }
}

export type Zoom = 'in' | 'out' | 'reset'

export function shortcutFor(input: {
  type: string, key: string, control: boolean, alt: boolean, meta: boolean, isComposing: boolean
}): Zoom | 'refresh' | null {
  if (input.type !== 'keyDown' || input.isComposing || input.alt || input.meta) return null
  if (input.key === 'F5') return 'refresh'
  if (!input.control) return null
  switch (input.key.toLowerCase()) {
    case 'r': return 'refresh'
    case '=':
    case '+': return 'in'
    case '-': return 'out'
    case '0': return 'reset'
    default: return null
  }
}

export function nextZoom(factor: number, action: Zoom): number {
  if (action === 'reset') return 1
  const percent = Math.round(factor * 100) + (action === 'in' ? 10 : -10)
  return Math.max(50, Math.min(300, percent)) / 100
}

export function canRegister(platform: string, packaged: boolean, origin: string): boolean {
  return platform === 'win32' && packaged && !['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname)
}

export function autoStartAction(
  settings: { autoStartInitialized?: boolean },
  system: { openAtLogin: boolean, executableWillLaunchAtLogin: boolean, launchItems: unknown[] }
): 'enable' | 'none' {
  // 任务管理器禁用的项仍然有登记，不能用 openAtLogin 为假判断首次安装。
  if (settings.autoStartInitialized || system.openAtLogin ||
      system.executableWillLaunchAtLogin || system.launchItems.length) return 'none'
  return 'enable'
}

export function trayIconFor({ systemDark, appDark, scaleFactor }: {
  systemDark?: boolean, appDark: boolean, scaleFactor: number
}): string {
  const theme = (systemDark ?? appDark) ? 'dark' : 'light'
  const size = [16, 20, 24, 32].find(px => px >= 16 * scaleFactor) ?? 32
  return 'tray-' + theme + '-' + size + '.png'
}

export function versionChanged(first: string | null, latest: string | null): boolean {
  return !!first && !!latest && first !== latest
}
