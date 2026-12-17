import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessage } from 'element-plus'
import { afterEach, expect, it, vi } from 'vitest'
import { fetchConsumableOptions, receiveConsumable } from '@/api/consumables'
import ConsumableManagementView from './ConsumableManagementView.vue'

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }))
vi.mock('@/api/consumables', () => ({
  fetchConsumableStock: async () => ({ data: [], meta: { total: 0 } }),
  fetchConsumableOptions: vi.fn(),
  receiveConsumable: vi.fn(),
}))

afterEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

async function openInbound() {
  vi.mocked(fetchConsumableOptions).mockResolvedValue({
    data: [
      { id: '1', name: '手套', specification: 'M', unit: '双' },
      { id: '2', name: '手套', specification: 'L', unit: '双' },
      { id: '3', name: '口罩', specification: 'M', unit: '个' },
      { id: '4', name: '口罩', specification: '儿童款', unit: '盒' },
    ],
    supplier_names: ['甲厂', '乙厂', ' 甲厂 ', ''],
  })
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() })
  const wrapper = mount(ConsumableManagementView, { global: {
    plugins: [ElementPlus],
    stubs: {
      teleport: true, ElTable: true, ElPagination: true,
      AppWindowDialog: { props: ['modelValue'], template: '<div v-if="modelValue"><slot/></div>' },
    },
  } })
  await wrapper.get('.consumable-actions button').trigger('click')
  await flushPromises()
  const inputs = wrapper.findAll<HTMLInputElement>('form input')
  const choices = async (index: number, expected: string[]) => {
    await inputs[index].trigger('focus')
    await flushPromises()
    const items = wrapper.get(`#${inputs[index].attributes('aria-controls')}`).findAll('[role="option"]')
    expect(items.map(item => item.text())).toEqual(expected)
    await items[0].trigger('click')
    await inputs[index].trigger('blur')
  }
  return { wrapper, inputs, choices }
}

it('规格按耗材名称过滤，同规格按名称带出单位，换名称或改为新规格时不沿用旧单位', async () => {
  const { wrapper, inputs, choices } = await openInbound()
  try {
    await choices(0, ['手套', '口罩'])
    await choices(1, ['M', 'L'])
    expect(inputs[2].element.value).toBe('双')
    await inputs[0].setValue('口罩')
    await flushPromises()
    expect(inputs[1].element.value).toBe('')
    expect(inputs[2].element.value).toBe('')
    expect(wrapper.text()).not.toContain('请填写此项')
    await choices(1, ['M', '儿童款'])
    expect(inputs[2].element.value).toBe('个')
    await inputs[1].setValue('儿童款')
    expect(inputs[2].element.value).toBe('盒')
    await inputs[1].setValue('新规格')
    expect(inputs[2].element.value).toBe('')
  } finally {
    wrapper.unmount()
  }
})

it.each([['', null], ['0', '0'], ['2', '2']])('手输新规格，选择单位和历史供应商，单价「%s」按原意提交', async (price, expected) => {
  const { wrapper, inputs, choices } = await openInbound()
  try {
    await choices(0, ['手套', '口罩'])
    await inputs[1].setValue(' XL ')
    await inputs[1].trigger('blur')
    await choices(2, ['双', '个', '盒'])
    await inputs[4].setValue('乙')
    await flushPromises()
    expect(wrapper.findAll('[role="option"]').map(item => item.text())).toEqual(['乙厂'])
    await inputs[4].setValue('')
    await choices(4, ['甲厂', '乙厂'])
    await inputs[3].setValue('5')
    if (price) await inputs[5].setValue(price)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(receiveConsumable).toHaveBeenCalledWith(expect.objectContaining({
      name: '手套', specification: 'XL', unit: '双', supplier_name: '甲厂', quantity: '5', unit_price: expected,
    }))
  } finally {
    wrapper.unmount()
  }
})
