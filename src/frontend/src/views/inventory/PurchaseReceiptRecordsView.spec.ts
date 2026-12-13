import { flushPromises, shallowMount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { fetchPurchaseReceiptRecords } from '@/api/inventory'
import { apiClient } from '@/api/request'
import PurchaseReceiptRecordsView from './PurchaseReceiptRecordsView.vue'

const permissions = new Set<string>()
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  user: { is_superuser: false }, hasPermission: (key: string) => permissions.has(key),
}) }))
vi.mock('@/api/inventory', () => ({ fetchPurchaseReceiptRecord: vi.fn(), fetchPurchaseReceiptRecords: vi.fn() }))
vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn() } }))

const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/records', name: 'purchase-receipt-records', component: PurchaseReceiptRecordsView },
] })
async function open(allowed: string[]) {
  allowed.forEach(key => permissions.add(key))
  await router.replace('/records')
  const wrapper = shallowMount(PurchaseReceiptRecordsView, { global: { plugins: [router, ElementPlus] } })
  await flushPromises()
  return wrapper
}
describe('品质检验来源', () => {
  beforeEach(() => {
    permissions.clear()
    vi.resetAllMocks()
    vi.mocked(fetchPurchaseReceiptRecords).mockImplementation(async ({ quality, q }) => ({
      data: [], total: q ? 0 : quality === 'PENDING' ? 7 : 31,
    }))
    vi.mocked(apiClient.get).mockImplementation(async (_url, config) => {
      const { q, quality } = config?.params as Parameters<typeof fetchPurchaseReceiptRecords>[0]
      return { data: { data: [], meta: { total: q ? 0 : quality === 'PENDING' ? 1 : 24 } } }
    })
  })
  it('只有外发权限时直接显示外发，两种状态各自显示全量单数', async () => {
    const wrapper = await open(['outsourcing.confirm_outsourcingqualityreceipt'])
    expect(wrapper.find('button[aria-label="采购入库"]').exists()).toBe(false)
    expect(fetchPurchaseReceiptRecords).not.toHaveBeenCalled()
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*1$/)
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/已检验\s*24$/)
    await wrapper.get('button[aria-label="已检验"]').trigger('click')
    await flushPromises()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/', { params: { q: '', quality: 'CHECKED', page: 1 } })
    expect(wrapper.get('footer').text()).toContain('共 24 条')
  })
  it('采购默认页直接看见两种来源的待检数，点击外发按钮回到外发待检第一页', async () => {
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt'])
    expect(wrapper.get('button[aria-label="采购入库"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7')
    const external = wrapper.get('button[aria-label="外发回货"]')
    expect(external.get('.receipt-count').text()).toBe('1')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/outsourcing-quality-receipts/', { params: { q: '', quality: 'PENDING', page: 1, page_size: 1 } })
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/31$/)
    await wrapper.get('button[aria-label="已检验"]').trigger('click')
    await external.trigger('click')
    await flushPromises()
    expect(external.attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('button[aria-label="待检"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/24$/)
    expect(wrapper.get('footer').text()).toContain('共 1 条')
  })
  it('只有采购权限时不显示外发数量，也不请求外发接口', async () => {
    const wrapper = await open(['inventory.quality_confirm_material'])
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7')
    expect(wrapper.find('button[aria-label="外发回货"]').exists()).toBe(false)
    expect(apiClient.get).not.toHaveBeenCalled()
  })
  it('搜索只过滤下面的状态数量，来源仍显示全部待检', async () => {
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt'])
    wrapper.getComponent({ name: 'ElInput' }).vm.$emit('update:modelValue', '找不到的单号')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7')
    expect(wrapper.get('button[aria-label="外发回货"]').get('.receipt-count').text()).toBe('1')
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*0$/)
    expect(wrapper.get('button[aria-label="已检验"]').text()).toMatch(/已检验\s*0$/)
    expect(wrapper.get('footer').text()).toContain('共 0 条')
    await wrapper.get('button[aria-label="采购入库"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*7$/)
    expect(wrapper.get('footer').text()).toContain('共 7 条')
  })
  it('读取外发角标失败时保持采购列表可用，重试能读回真实数量', async () => {
    vi.mocked(apiClient.get).mockRejectedValueOnce(new Error('网络不可用'))
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt'])
    expect(wrapper.get('button[aria-label="外发回货"]').find('.receipt-count').exists()).toBe(false)
    expect(wrapper.get('footer').text()).toContain('共 7 条')
    const alert = wrapper.getComponent({ name: 'ElAlert' })
    expect(alert.props('title')).toContain('数量')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'ElAlert' }).exists()).toBe(false)
    expect(wrapper.get('button[aria-label="外发回货"]').get('.receipt-count').text()).toBe('1')
  })
  it('快速切到外发后，较晚返回的采购待检不能覆盖外发列表和角标', async () => {
    let finishPurchase!: (value: Awaited<ReturnType<typeof fetchPurchaseReceiptRecords>>) => void
    vi.mocked(fetchPurchaseReceiptRecords).mockImplementationOnce(() => new Promise(resolve => { finishPurchase = resolve }))
    const wrapper = await open(['inventory.receive_material', 'outsourcing.view_outsourcingqualityreceipt'])
    await wrapper.get('button[aria-label="外发回货"]').trigger('click')
    await flushPromises()
    finishPurchase({ data: [], total: 99 })
    await flushPromises()
    expect(wrapper.get('button[aria-label="采购入库"]').get('.receipt-count').text()).toBe('7')
    expect(wrapper.get('button[aria-label="待检"]').text()).toMatch(/待检\s*1$/)
    expect(wrapper.get('footer').text()).toContain('共 1 条')
  })
})
