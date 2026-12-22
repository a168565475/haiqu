import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import UnderlineTabs from './UnderlineTabs.vue'

const items = { warehouse: '仓库收货', manual: '手录记录', opening: '期初与调账' }

it('点击切换；左右键只移动焦点，不切换', async () => {
  const wrapper = mount(UnderlineTabs, { attachTo: document.body, props: { items, modelValue: 'warehouse', label: '来源' } })
  try {
    const tabs = wrapper.findAll('[role="tab"]')
    expect(tabs.map(tab => tab.attributes('aria-selected'))).toEqual(['true', 'false', 'false'])
    expect(tabs.map(tab => tab.attributes('tabindex'))).toEqual(['0', '-1', '-1'])
    await tabs[0]!.trigger('keydown', { key: 'ArrowRight' })
    expect(document.activeElement).toBe(tabs[1]!.element)
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    await tabs[1]!.trigger('keydown', { key: 'ArrowLeft' })
    await tabs[0]!.trigger('keydown', { key: 'ArrowLeft' })
    expect(document.activeElement).toBe(tabs[2]!.element)
    await tabs[2]!.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([['opening']])
  } finally { wrapper.unmount() }
})
