import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import OutsourcingSelect from './OutsourcingSelect.vue'

const options = [
  { value: 'a', label: '一厂', description: 'WF-1' },
  { value: 'b', label: '二厂', description: 'WF-2' },
]
const mountSelect = () => mount(OutsourcingSelect, {
  attachTo: document.body, props: { label: '接收加工厂和车缝单', modelValue: 'a', options },
})
afterEach(() => { document.body.replaceChildren() })

describe('外发详情单选', () => {
  it('在本页展开选项，确认后返回字段并单选；当前去向带有单号和选中标识', async () => {
    const wrapper = mountSelect()
    const trigger = wrapper.get('[role="combobox"]')
    await trigger.trigger('click')
    const menu = wrapper.get('[role="listbox"]')
    expect(trigger.attributes('aria-controls')).toBe(menu.attributes('id'))
    const choices = menu.findAll('[role="option"]')
    expect(choices[0]!.attributes('aria-selected')).toBe('true')
    expect(choices[0]!.text()).toContain('WF-1')
    await choices[1]!.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([['b']])
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(document.activeElement).toBe(trigger.element)
    wrapper.unmount()
  })

  it('支持方向键定位和回车选择，Escape 仅关闭当前菜单，点字段外也能收起', async () => {
    const wrapper = mountSelect()
    const trigger = wrapper.get('[role="combobox"]')
    await trigger.trigger('keydown', { key: 'ArrowDown' })
    await trigger.trigger('keydown', { key: 'End' })
    expect(trigger.attributes('aria-activedescendant')).toBe(wrapper.findAll('[role="option"]')[1]!.attributes('id'))
    await trigger.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')).toEqual([['b']])
    const outer = vi.fn()
    document.body.addEventListener('keydown', outer)
    try {
      await trigger.trigger('click')
      await trigger.trigger('keydown', { key: 'Escape' })
      expect(outer).not.toHaveBeenCalled()
      expect(trigger.attributes('aria-expanded')).toBe('false')
      await trigger.trigger('click')
      document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }))
      await flushPromises()
      expect(trigger.attributes('aria-expanded')).toBe('false')
      expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
    } finally { document.body.removeEventListener('keydown', outer); wrapper.unmount() }
  })
})
