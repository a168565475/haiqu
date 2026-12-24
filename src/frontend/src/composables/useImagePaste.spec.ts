import { defineComponent, h, ref } from 'vue'
import { mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { pageActiveKey } from './usePageActive'
import { useImagePaste } from './useImagePaste'

const screenshot = () => new File(['x'], 'image.png', { type: 'image/png' })
let wrappers: VueWrapper[] = []

function paste(files: File[], { text = '', target = document.body as HTMLElement } = {}) {
  const event = Object.assign(new Event('paste', { bubbles: true, cancelable: true }), {
    clipboardData: {
      getData: () => text,
      items: files.map(file => ({ kind: 'file', type: file.type, getAsFile: () => file })),
    },
  })
  target.dispatchEvent(event)
  return event
}
function open(active: () => boolean, pageActive = ref(true)) {
  const receive = vi.fn<(files: File[]) => void>()
  const wrapper = mount(defineComponent({ setup() { useImagePaste(active, receive); return () => h('div') } }), {
    global: { provide: { [pageActiveKey as symbol]: pageActive } },
  })
  wrappers.push(wrapper)
  return { receive, wrapper }
}
afterEach(() => { wrappers.forEach(item => item.unmount()); wrappers = []; document.body.innerHTML = '' })

describe('按 Ctrl+V 粘贴图片', () => {
  it('截图换成带时间的名字，复制的图片文件保留原名', () => {
    const { receive } = open(() => true)
    const event = paste([screenshot(), new File(['x'], '折叠椅.jpg', { type: 'image/jpeg' })])
    expect(event.defaultPrevented).toBe(true)
    expect(receive.mock.calls[0]![0].map(file => file.name)).toEqual([expect.stringMatching(/^截图-\d{6}\.png$/), '折叠椅.jpg'])
  })

  it('没有打开窗口、页面在后台或已关闭时不接收', () => {
    const active = ref(false)
    const pageActive = ref(true)
    const { receive, wrapper } = open(() => active.value, pageActive)
    paste([screenshot()])
    active.value = true
    pageActive.value = false
    paste([screenshot()])
    pageActive.value = true
    wrapper.unmount()
    paste([screenshot()])
    expect(receive).not.toHaveBeenCalled()
  })

  it('粘贴文字照常进输入框；Excel 单元格带的图片不当成上传', () => {
    const { receive } = open(() => true)
    const input = document.body.appendChild(document.createElement('input'))
    expect(paste([], { text: '100' }).defaultPrevented).toBe(false)
    expect(paste([screenshot()], { text: '100', target: input }).defaultPrevented).toBe(false)
    expect(receive).not.toHaveBeenCalled()
    paste([screenshot()], { target: input })
    expect(receive).toHaveBeenCalledOnce()
  })

  it('两个窗口叠在一起时只有一个接收', () => {
    const first = open(() => true)
    const second = open(() => true)
    paste([screenshot()])
    expect(first.receive.mock.calls.length + second.receive.mock.calls.length).toBe(1)
  })
})
