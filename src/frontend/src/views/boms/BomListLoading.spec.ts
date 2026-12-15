import { flushPromises, shallowMount } from '@vue/test-utils'
import { defineComponent, ref } from 'vue'
import ElementPlus, { ElInput, ElSelect } from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/boms'
import BomListView from './BomListView.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }))
vi.mock('@/api/boms', async original => ({ ...await original<typeof import('@/api/boms')>(), fetchBoms: vi.fn(), fetchBomOptions: vi.fn(), fetchBomFilterOptions: vi.fn() }))
const options = { product_categories: [] }
const mount = () => shallowMount(BomListView, { global: { plugins: [ElementPlus] } })

describe('BOM 列表分区读取', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.fetchBoms).mockResolvedValue({ data: [], meta: { total: 4, total_pages: 1 } } as never)
    vi.mocked(api.fetchBomOptions).mockResolvedValue(options as never)
    vi.mocked(api.fetchBomFilterOptions).mockResolvedValue(options)
  })
  it('切到编辑再点原标签，按上次查询重读并保留输入、筛选和分页，关闭后重新打开不沿用', async () => {
    vi.mocked(api.fetchBoms).mockResolvedValue({ data: [], meta: { total: 65, total_pages: 4 } } as never)
    const visible = ref(true)
    const host = shallowMount(defineComponent({
      components: { BomListView }, setup: () => ({ visible }),
      template: '<KeepAlive><BomListView v-if="visible" /></KeepAlive>',
    }), { global: { plugins: [ElementPlus], stubs: { BomListView: false, KeepAlive: false } } })
    await flushPromises()
    expect(api.fetchBoms).toHaveBeenCalledTimes(1)
    const vm = host.getComponent(BomListView).vm as unknown as {
      filters: { q: string; status: string; product_catalog_category_id: string }
      updatedRange: [string, string]; page: number; pageSize: number; loadRows: () => Promise<boolean>
    }
    Object.assign(vm.filters, { q: 'HT26', status: 'VERIFIED', product_catalog_category_id: 'chair' })
    vm.updatedRange = ['2026-10-01', '2026-12-13']
    vm.page = 2; vm.pageSize = 20
    await vm.loadRows()
    vm.filters.q = 'HT26220'
    visible.value = false
    await flushPromises()
    vi.mocked(api.fetchBoms).mockClear()
    visible.value = true
    await flushPromises()
    expect(api.fetchBoms).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
      page: 2, page_size: 20, q: 'HT26', status: 'VERIFIED', product_catalog_category_id: 'chair',
      updated_after: '2026-10-01', updated_before: '2026-12-13',
    }))
    const current = host.getComponent(BomListView).vm as unknown as typeof vm
    expect(current.filters.q).toBe('HT26220')
    expect(current.updatedRange).toEqual(['2026-10-01', '2026-12-13'])
    host.unmount()
    const reopened = mount(); await flushPromises()
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({
      page: 1, page_size: 50, q: undefined, status: undefined, product_catalog_category_id: undefined, updated_after: undefined,
    }))
    reopened.unmount()
  })
  it('新产品类别与旧产品类别分别传参，切换和重置不残留另一来源', async () => {
    vi.mocked(api.fetchBomFilterOptions).mockResolvedValue({
      product_categories: [{ id: 'same-id', category_name: '椅子' }],
      product_catalog_categories: [{ id: 'same-id', category_name: '椅子' }],
    })
    const wrapper = mount(); await flushPromises()
    const category = wrapper.findAllComponents(ElSelect)[1]!
    category.vm.$emit('update:modelValue', 'catalog:same-id')
    category.vm.$emit('change'); await flushPromises()
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({
      product_catalog_category_id: 'same-id', product_category_id: undefined,
    }))
    category.vm.$emit('update:modelValue', 'same-id')
    category.vm.$emit('change'); await flushPromises()
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({
      product_catalog_category_id: undefined, product_category_id: 'same-id',
    }))
    const vm = wrapper.vm as unknown as { resetFilters: () => void }
    vm.resetFilters(); await flushPromises()
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({
      product_catalog_category_id: undefined, product_category_id: undefined,
    }))
    wrapper.unmount()
  })
  it('慢筛选选项不拖住列表，搜索不重新读取选项', async () => {
    vi.mocked(api.fetchBomOptions).mockReturnValue(new Promise(() => {}))
    vi.mocked(api.fetchBomFilterOptions).mockReturnValue(new Promise(() => {}))
    const wrapper = mount(); await flushPromises()
    const vm = wrapper.vm as unknown as { total: number; loading: boolean; search: () => void }
    expect(vm.total).toBe(4); expect(vm.loading).toBe(false)
    vm.search(); await flushPromises()
    expect(api.fetchBoms).toHaveBeenCalledTimes(2)
    expect(api.fetchBomFilterOptions).toHaveBeenCalledTimes(1)
    expect(api.fetchBomOptions).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('新筛选结果优先，列表失败保留错误且可重新加载', async () => {
    const wrapper = mount(); await flushPromises()
    const vm = wrapper.vm as unknown as { loadRows: () => Promise<boolean>; total: number; errorMessage: string }
    let finish!: (value: never) => void
    vi.mocked(api.fetchBoms).mockReturnValueOnce(new Promise(resolve => { finish = resolve })).mockResolvedValueOnce({ data: [], meta: { total: 2, total_pages: 1 } } as never)
    const first = vm.loadRows(); await vm.loadRows(); finish({ data: [], meta: { total: 1, total_pages: 1 } } as never); await first
    expect(vm.total).toBe(2)
    vi.mocked(api.fetchBoms).mockRejectedValueOnce(new Error('列表失败'))
    await vm.loadRows(); expect(vm.total).toBe(0); expect(vm.errorMessage).toBe('列表失败')
    await vm.loadRows(); expect(vm.total).toBe(4); expect(vm.errorMessage).toBe('')
    wrapper.unmount()
  })
  it('回车、放大镜和清空保留状态、类别与日期筛选，中文输入确认不提交', async () => {
    const wrapper = shallowMount(BomListView, { global: { plugins: [ElementPlus], stubs: { ElInput: false, ElButton: false } } }); await flushPromises()
    const vm = wrapper.vm as unknown as { page: number; filters: { status: string; product_category_id: string }; updatedRange: [string, string] }
    vm.page = 4; vm.filters.status = 'VERIFIED'; vm.filters.product_category_id = 'category-1'; vm.updatedRange = ['2026-10-01', '2026-10-16']
    const input = wrapper.get('.search-filter input')
    await input.setValue('  BOM-01  ')
    vi.mocked(api.fetchBoms).mockClear()
    await input.trigger('keydown', { key: 'Enter', isComposing: true })
    expect(api.fetchBoms).not.toHaveBeenCalled(); expect(vm.page).toBe(4)
    await input.trigger('keydown', { key: 'Enter' }); await flushPromises()
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, q: 'BOM-01', status: 'VERIFIED', product_category_id: 'category-1', updated_after: '2026-10-01', updated_before: '2026-10-16' }))
    vm.page = 3
    await wrapper.get('button[aria-label="搜索 BOM"]').trigger('click'); await flushPromises()
    expect(api.fetchBoms).toHaveBeenCalledTimes(2); expect(vm.page).toBe(1)
    vm.page = 2
    wrapper.findComponent(ElInput).vm.$emit('update:modelValue', '')
    wrapper.findComponent(ElInput).vm.$emit('clear'); await flushPromises()
    expect(api.fetchBoms).toHaveBeenCalledTimes(3)
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, q: undefined, status: 'VERIFIED', product_category_id: 'category-1', updated_after: '2026-10-01', updated_before: '2026-10-16' }))
    expect(wrapper.find('.status-tabs').exists()).toBe(false)
    expect(wrapper.find('.erp-list-toolbar .bom-filter-actions').exists()).toBe(true)
    wrapper.unmount()
  })
})
