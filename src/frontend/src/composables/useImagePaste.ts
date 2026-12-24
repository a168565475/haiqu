import { onBeforeUnmount, onMounted } from 'vue'
import { usePageActive } from '@/composables/usePageActive'

const SUFFIX: Record<string, string> = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/gif': 'gif', 'image/webp': 'webp' }

function isTextField(target: EventTarget | null) {
  return target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA'].includes(target.tagName))
}

/** 截图在剪贴板里都叫 image.png，换成带时间的名字；复制的图片文件保留原名。 */
function named(file: File, order: number) {
  if (!/^image\.\w+$/i.test(file.name)) return file
  const stamp = new Date().toTimeString().slice(0, 8).replaceAll(':', '')
  return new File([file], `截图-${stamp}${order ? `-${order + 1}` : ''}.${SUFFIX[file.type] || 'png'}`, { type: file.type })
}

function pastedImages(event: ClipboardEvent): File[] {
  const data = event.clipboardData
  // 从 Excel 复制的单元格同时带文字和图片；光标在输入框里时按文字粘贴。
  if (!data || (isTextField(event.target) && data.getData('text/plain'))) return []
  return Array.from(data.items)
    .filter(item => item.kind === 'file' && item.type.startsWith('image/'))
    .flatMap(item => item.getAsFile() ?? [])
    .map(named)
}

/** 上传图片的窗口打开时，按 Ctrl+V 直接粘贴截图或复制的图片。窗口叠在一起时只有一个接收。 */
export function useImagePaste(active: () => boolean, receive: (files: File[]) => void) {
  const pageActive = usePageActive()

  function onPaste(event: ClipboardEvent) {
    if (event.defaultPrevented || !pageActive.value || !active()) return
    const files = pastedImages(event)
    if (!files.length) return
    event.preventDefault()
    receive(files)
  }

  onMounted(() => document.addEventListener('paste', onPaste))
  onBeforeUnmount(() => document.removeEventListener('paste', onPaste))
}
