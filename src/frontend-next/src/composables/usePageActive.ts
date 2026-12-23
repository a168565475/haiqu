import { inject, onActivated, ref, type InjectionKey, type Ref } from 'vue'

export const pageActiveKey: InjectionKey<Readonly<Ref<boolean>>> = Symbol('page-active')

// 顶栏和独立窗口等不在页面标签内的组件始终按原行为显示。
export function usePageActive() {
  return inject(pageActiveKey, ref(true))
}

// 首次加载仍由页面的初始化逻辑负责。
export function onPageReturn(refresh: () => void) {
  let opened = false
  onActivated(() => {
    if (opened) refresh()
    opened = true
  })
}
