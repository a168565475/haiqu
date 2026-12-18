import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus, { ElMessage } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import type { BomDetail, BomPendingCatalogItem } from '@/types/bom'
import type { MaterialCatalog } from '@/types/materialCatalog'
import BomPendingCatalogDialog from './BomPendingCatalogDialog.vue'
import { blankLine } from './bomEditorHelpers'

const api = vi.hoisted(() => ({ rows: vi.fn(), detail: vi.fn(), list: vi.fn(), options: vi.fn() }))
vi.mock('@/api/boms', () => ({ fetchBomPendingCatalog: api.rows }))
vi.mock('@/api/materialCatalog', async original => ({
  ...await original<typeof import('@/api/materialCatalog')>(),
  fetchMaterialCatalog: api.detail, fetchMaterialCatalogs: api.list, fetchMaterialCatalogOptions: api.options,
  materialCatalogError: (error: Error) => error.message,
}))
const catalog: MaterialCatalog = {
  id: 'catalog-1', name: '平纹织带', category_key: 'AUXILIARY', template_key: 'AUXILIARY_GENERAL',
  updated_at: 'v1', spray_enabled: false, base_warehouse_id: null, semi_warehouse_id: null,
  values: [{ id: 'spec', scope: 'BASE', field_key: 'specification', value: '25mm', parent_id: null }],
  units: [{ id: 'length', scope: 'BASE', unit_id: 'meter', unit_name: '米' }],
}
const first: BomPendingCatalogItem = {
  line_id: 'a', section: '辅料类', sheet: '用料', cell: 'D58', source_name: '织带', unit: '米',
  source_text: 'D58 织带  H58 2.5CM/黑色/丙纶', source_specification: '2.5CM/黑色/丙纶', reason: '规格待核',
  candidates: [{ id: catalog.id, name: catalog.name, category: '辅料类', specification: '25mm', confirmed_bom_count: 9,
    selection: { catalog_version: 'v1', attributes: { specification: '25mm' }, unit_id: 'meter', scope: 'BASE', processing_state: 'RAW' } }],
}
const second = { ...first, line_id: 'b', cell: 'D59', source_text: 'D59 织带', candidates: [] }
const lines = () => reactive(new Map(['a', 'b'].map(id => [id, { ...blankLine('米'), id, part_name: '织带', unit_consumption: '0.25' }])))
let page: VueWrapper | undefined
async function open(source = lines()) {
  page = mount(BomPendingCatalogDialog, {
    props: { bom: { id: 'bom', production_task_number: 'HT01' } as BomDetail, lines: source, busy: false },
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' } } },
  })
  await flushPromises()
  return page
}
beforeEach(() => {
  vi.clearAllMocks()
  api.rows.mockResolvedValue([first, second])
  api.detail.mockResolvedValue({ data: catalog })
  api.list.mockResolvedValue({ data: [catalog], meta: { page: 1, total_pages: 1 } })
  api.options.mockResolvedValue({ categories: [{ key: 'AUXILIARY', templates: [{ key: 'AUXILIARY_GENERAL',
    fields: [{ key: 'specification', label: '规格' }, { key: 'unit', label: '单位' }] }] }] })
})
afterEach(() => { page?.unmount(); vi.restoreAllMocks() })

describe('待核选档弹窗', () => {
  it('已归档的旧档案 ID 不计作已选，显示原单信息，等待人工核对后选定', async () => {
    const source = lines()
    Object.assign(source.get('a')!, { material_catalog_id: 'old', material_catalog_archived: true })
    api.rows.mockResolvedValue([{ ...first, reason: '档案已归档，请重新选档', sheet: '', cell: '' }, second])
    const wrapper = await open(source)
    expect(wrapper.text()).toContain('已选 0 / 2')
    expect(wrapper.text()).toContain('档案已归档，请重新选档')
    expect(wrapper.text()).toContain('原单明细')
    expect(api.detail).not.toHaveBeenCalled()
    expect(wrapper.emitted('choose')).toBeUndefined()
    await wrapper.get('tbody button').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('choose')).toEqual([['a', catalog, first.candidates[0].selection]])
  })

  it('行内提示和筛选项都使用员工能看懂的原因', async () => {
    api.rows.mockResolvedValue([
      { ...first, reason: '存在泛名和更具体的相近档案，请核对品名和用途' },
      { ...second, reason: '当前可见的已确认使用记录不足两份 BOM' },
    ])
    const wrapper = await open()
    const labels = ['有名字更具体的相近档案，请确认用哪个', '查到的已确认 BOM 中，不到 2 张用过这个档案，请核对']
    expect(wrapper.findAll('.reason').map(item => item.text())).toEqual(labels)
    const filter = wrapper.findAllComponents({ name: 'ElSelect' }).find(el => el.props('ariaLabel') === '筛选待核原因')!
    expect(filter.findAllComponents({ name: 'ElOption' }).map(item => item.props('label'))).toEqual(labels)
    filter.vm.$emit('update:modelValue', labels[1])
    await flushPromises()
    expect(wrapper.findAll('article').map(item => item.attributes('data-line-id'))).toEqual(['b'])
  })

  it('展示原文、格址、已确认次数和真实候选，搜索后仍按稳定行 ID 选定', async () => {
    const wrapper = await open()
    expect(wrapper.text()).toContain(first.source_text)
    expect(wrapper.get('.reason').text()).toBe(first.reason)
    expect(wrapper.text()).toContain('9 次')
    expect(wrapper.text()).toContain('未找到候选')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.emitted('choose')).toBeUndefined()
    await wrapper.get('.filters .el-input input').setValue('d58')
    expect(wrapper.findAll('article')).toHaveLength(1)
    await wrapper.get('tbody button').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('choose')).toEqual([['a', catalog, first.candidates[0].selection]])
    expect(wrapper.emitted('save')).toBeUndefined()
  })

  it('候选过期不填入，不匹配的分区也不能直接选定', async () => {
    const message = vi.spyOn(ElMessage, 'warning')
    api.detail.mockResolvedValue({ data: { ...catalog, updated_at: 'v2' } })
    api.rows.mockResolvedValue([first, { ...second, candidates: [{ ...first.candidates[0], category: '面料类' }] }])
    const wrapper = await open()
    expect(wrapper.text()).toContain('跨分区待核')
    expect(wrapper.findAll('tbody button')).toHaveLength(1)
    await wrapper.get('tbody button').trigger('click')
    await flushPromises()
    expect(message).toHaveBeenCalledWith(expect.stringContaining('版本'))
    expect(wrapper.emitted('choose')).toBeUndefined()
  })

  it('无完整属性时使用现有选料面板，选好后再回填，取消前不影响原行', async () => {
    api.rows.mockResolvedValue([{ ...first, candidates: [{ ...first.candidates[0], selection: null }] }, second])
    const source = lines()
    const wrapper = await open(source)
    await wrapper.get('tbody button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('应用选择')
    expect(wrapper.emitted('choose')).toBeUndefined()
    expect(api.detail).toHaveBeenCalledWith(catalog.id)
    expect(wrapper.find('.selection-error').exists(), wrapper.get('.picker').text()).toBe(false)
    const choices = wrapper.findAll('.attribute-group input[type="radio"]')
    expect(choices).toHaveLength(2)
    for (const choice of choices) await choice.setValue(true)
    await wrapper.get('.picker > button.el-button--primary').trigger('click')
    expect(wrapper.emitted('choose')?.[0]).toMatchObject(['a', { id: catalog.id }, { unit_id: 'meter', attributes: { specification: '25mm' } }])
    expect(source.get('a')).toMatchObject({ part_name: '织带', unit_consumption: '0.25' })
  })

  it('查询失败不伪装成零待核，可重试', async () => {
    api.rows.mockRejectedValueOnce(new Error('读取失败'))
    const wrapper = await open()
    expect(wrapper.get('[role=alert]').text()).toContain('读取失败')
    await wrapper.get('[role=alert] button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain(first.source_text)
  })
})
