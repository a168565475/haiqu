import { flushPromises, mount } from '@vue/test-utils'
import { ElMessage } from 'element-plus'
import { defineComponent, h, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyMaterialSelection } from './materialSelection'
import MaterialSelectionPanel from './MaterialSelectionPanel.vue'
import { blankLine } from '@/views/boms/bomEditorHelpers'
import type { MaterialCatalog } from '@/types/materialCatalog'

const api = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn(), options: vi.fn(), publicOptions: vi.fn(), create: vi.fn(), addValue: vi.fn(), addUnit: vi.fn() }))
const sampleApi = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn(), options: vi.fn(), publicOptions: vi.fn(), crafts: vi.fn() }))
vi.mock('@/api/sampleMaterialSources', () => ({ fetchSampleMaterials: sampleApi.list, fetchSampleMaterial: sampleApi.detail,
  fetchSampleMaterialOptions: sampleApi.options, fetchSamplePublicOptions: sampleApi.publicOptions, fetchSampleMaterialCrafts: sampleApi.crafts }))
vi.mock('@/api/materialCatalog', () => ({
  createMaterialCatalog: api.create,
  fetchMaterialCatalogs: api.list, fetchMaterialCatalog: api.detail, fetchMaterialCatalogOptions: api.options,
  fetchPublicMaterialOptions: api.publicOptions, addMaterialAttributeValue: api.addValue, addMaterialAllowedUnit: api.addUnit,
  materialCatalogError: (error: Error) => error.message,
}))
vi.mock('@/api/boms', () => ({ fetchBomCatalogSelectionOptions: vi.fn().mockResolvedValue({ crafts: [] }) }))
const catalog: MaterialCatalog = {
  id: 'A', name: '铁管A', category_key: 'TUBE', template_key: 'TUBE', spray_enabled: false, updated_at: '2026-10-29T00:00:00Z',
  base_warehouse_id: null, semi_warehouse_id: null,
  values: [
    { id: 'shape1', scope: 'BASE', field_key: 'shape', value: '方管', parent_id: null },
    { id: 'shape2', scope: 'BASE', field_key: 'shape', value: '圆管', parent_id: null },
    { id: 'size1', scope: 'BASE', field_key: 'section_size', value: '25*25', parent_id: 'shape1' },
    { id: 'size2', scope: 'BASE', field_key: 'section_size', value: '32', parent_id: 'shape2' },
    { id: 'material', scope: 'BASE', field_key: 'material', value: '铁', parent_id: null },
  ], units: [{ id: 'allowed', scope: 'BASE', unit_id: 'root', unit_name: '根' }],
}
it('面料选料将织物规格和门幅分别写回草稿', () => {
  const line = blankLine()
  applyMaterialSelection(line, { ...catalog, category_key: 'FABRIC', template_key: 'FABRIC' }, {
    catalog_version: catalog.updated_at, scope: 'BASE', processing_state: 'RAW',
    attributes: { fabric_spec: '300*300D', width: '1.5' }, unit_name: '米',
  })
  expect(line.specification).toBe('300*300D')
  expect(line.fabric_width).toBe('1.5')
})

function publicOptions() {
  return {
    category_key: 'TUBE', template_key: 'TUBE', scope: 'BASE', fields: [],
    values: [
      ...catalog.values.map(value => ({ ...value, id: `public-${value.id}`, parent_id: value.parent_id ? `public-${value.parent_id}` : null })),
      { id: 'public-aluminium', scope: 'BASE', field_key: 'material', value: '公共铝', parent_id: null },
    ],
    units: [{ id: 'root', unit_name: '根' }],
  }
}
beforeEach(() => {
  vi.clearAllMocks()
  api.list.mockResolvedValue({ data: [catalog, { ...catalog, id: 'B', name: '铁管B' }], meta: { total_pages: 1 } })
  api.detail.mockImplementation(async (id: string) => ({ data: id === 'A' ? catalog : { ...catalog, id, name: '铁管B', values: [], units: [] }, etag: 'v1' }))
  api.publicOptions.mockImplementation(async () => publicOptions())
  api.options.mockResolvedValue({ categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', fields: [
    { key: 'material', label: '材质', kind: 'text' }, { key: 'shape', label: '形状', kind: 'shape' },
    { key: 'section_size', label: '规格', kind: 'dimension' }, { key: 'unit', label: '可用单位', kind: 'unit' },
  ] }] }] })
})
async function start() {
  const line = reactive(blankLine())
  const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '管材类' } })
  await flushPromises()
  await wrapper.findAll('.name-option')[0]!.trigger('click')
  await flushPromises()
  return { wrapper, line }
}

describe('打样流程选料', () => {
  it('打样管材只选择需求属性，去掉长度且不改变通用面板字段', async () => {
    const definitions = { categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', fields: [
      { key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
      { key: 'shape', label: '截面形状', kind: 'shape' }, { key: 'section_size', label: '规格', kind: 'dimension' },
      { key: 'thickness', label: '厚度', kind: 'text' }, { key: 'length', label: '长度', kind: 'text' },
      { key: 'unit', label: '可用单位', kind: 'unit' },
    ] }] }] }
    api.options.mockResolvedValue(definitions)
    sampleApi.options.mockResolvedValue(definitions)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    sampleApi.detail.mockImplementation(api.detail.getMockImplementation()!)
    sampleApi.publicOptions.mockImplementation(async () => ({ ...publicOptions(), values: [...publicOptions().values,
      { id: 'thickness', scope: 'BASE', field_key: 'thickness', value: '1.2', parent_id: null },
      { id: 'color', scope: 'BASE', field_key: 'color', value: '黑色', parent_id: null },
    ] }))
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '管材类', source: 'sample', fixedUnit: '根' } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-group legend').map(item => item.text())).toEqual(['管材类型', '规格', '厚度', '材质', '颜色'])
    await choose(wrapper, '方管')
    await choose(wrapper, '25*25')
    expect(line.material_selection?.attributes).toMatchObject({ shape: '方管', section_size: '25*25' })
    expect(line.material_selection?.attributes).not.toHaveProperty('length')
    expect(line.unit).toBe('根')
    wrapper.unmount()
    const standard = await start()
    expect(standard.wrapper.findAll('.attribute-group legend').map(item => item.text())).toContain('长度')
    standard.wrapper.unmount()
  })
  it('打样隐藏无候选的属性，未选管材类型时仍保留规格引导，通用面板不变', async () => {
    const definitions = { categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', fields: [
      { key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
      { key: 'shape', label: '截面形状', kind: 'shape' }, { key: 'section_size', label: '规格', kind: 'dimension' },
      { key: 'thickness', label: '厚度', kind: 'text' }, { key: 'unit', label: '可用单位', kind: 'unit' },
    ] }] }] }
    api.options.mockResolvedValue(definitions)
    sampleApi.options.mockResolvedValue(definitions)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    sampleApi.detail.mockImplementation(api.detail.getMockImplementation()!)
    sampleApi.publicOptions.mockImplementation(async () => publicOptions())
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '管材类', source: 'sample', fixedUnit: '根' } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-group legend').map(item => item.text())).toEqual(['管材类型', '规格', '材质'])
    const specification = wrapper.findAll('.attribute-group').find(item => item.get('legend').text() === '规格')!
    expect(specification.attributes('disabled')).toBeDefined()
    expect(specification.text()).toContain('请先选择截面形状')
    await choose(wrapper, '方管')
    expect(specification.attributes('disabled')).toBeUndefined()
    expect(specification.text()).toContain('25*25')
    wrapper.unmount()

    const standard = await start()
    const labels = standard.wrapper.findAll('.attribute-group legend').map(item => item.text())
    expect(labels).toContain('厚度')
    expect(labels).toContain('颜色')
    standard.wrapper.unmount()
  })
  it('打样没有当前候选但有历史值的属性仍可见，不清空历史内容', async () => {
    sampleApi.options.mockResolvedValue({ categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', fields: [
      { key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
      { key: 'shape', label: '截面形状', kind: 'shape' }, { key: 'section_size', label: '规格', kind: 'dimension' },
      { key: 'thickness', label: '厚度', kind: 'text' },
    ] }] }] })
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    sampleApi.detail.mockImplementation(api.detail.getMockImplementation()!)
    sampleApi.publicOptions.mockImplementation(async () => publicOptions())
    const line = reactive(blankLine('根'))
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE', processing_state: 'RAW',
      category_key: 'TUBE', template_key: 'TUBE', name: '历史管材', unit_id: 'root', unit_name: '根', processing_stage: 'RAW', display_name: '历史管材',
      attributes: { material: '铁', shape: '方管', section_size: '25*25', thickness: '历史厚度', color: '历史颜色' } }
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '管材类', source: 'sample', fixedUnit: '根' } })
    await flushPromises()
    expect(wrapper.findAll('.attribute-group legend').map(item => item.text())).toEqual(['管材类型', '规格', '厚度', '材质', '颜色'])
    expect(wrapper.findAll('.historical-value').map(item => item.text())).toEqual(['历史厚度（历史值，待重选）', '历史颜色（历史值，待重选）'])
    expect(line.material_selection?.attributes).toMatchObject({ thickness: '历史厚度', color: '历史颜色' })
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('仅使用打样窄源且不暴露完整维护入口，仍可选择品名属性', async () => {
    sampleApi.options.mockImplementation(api.options.getMockImplementation()!)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    sampleApi.detail.mockImplementation(api.detail.getMockImplementation()!)
    sampleApi.publicOptions.mockImplementation(api.publicOptions.getMockImplementation()!)
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '管材类', source: 'sample' } })
    await flushPromises()
    expect(sampleApi.options).toHaveBeenCalledOnce()
    expect(sampleApi.list).toHaveBeenCalledOnce()
    expect(wrapper.find('.maintain-link').exists()).toBe(false)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(sampleApi.detail).toHaveBeenCalledWith('A')
    expect(sampleApi.publicOptions).toHaveBeenCalledWith({ category_key: 'TUBE', template_key: 'TUBE', scope: 'BASE' })
    expect(wrapper.emitted('loaded')?.[0]?.[0]).toEqual(catalog)
    expect(api.list).not.toHaveBeenCalled()
    expect(api.detail).not.toHaveBeenCalled()
    expect(api.options).not.toHaveBeenCalled()
    expect(api.publicOptions).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
async function choose(wrapper: ReturnType<typeof mount>, label: string) {
  const candidate = wrapper.findAll('.attribute-value').find(item => item.text() === label)
  expect(candidate, label).toBeTruthy()
  await candidate!.get('input').setValue(true)
}
async function history() {
  const line = reactive(blankLine('根'))
  line.material_catalog_id = 'A'
  line.material_selection_snapshot = {
    schema_version: 1, catalog_id: 'A', catalog_version: '2026-10-28T00:00:00Z', category_key: 'TUBE', template_key: 'TUBE',
    name: '历史铁管A', scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW', completed_craft: null, semi_kind: null,
    attributes: { material: '历史材质', shape: '方管', section_size: '25*25' }, unit_id: 'root', unit_name: '根', display_name: '历史铁管A',
  }
  const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '管材类', refreshKey: 0 } })
  await flushPromises()
  return { wrapper, line }
}

describe('普通颜色三字段选择', () => {
  function prepare(categoryKey = 'FABRIC') {
    const data = { ...catalog, category_key: categoryKey, template_key: categoryKey, name: '选料品名' }
    const fields = [{ key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' }]
    const colors = [
      { id: 'color-a', color_card: 'A色卡', color_code: '101', color_name: '米白' },
      { id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白' },
      { id: 'color-c', color_card: '', color_code: '', color_name: '黑色' },
    ].map(row => ({ ...row, product_color_id: row.id, scope: 'BASE', field_key: 'color', value: row.color_name, parent_id: null }))
    api.list.mockResolvedValue({ data: [data], meta: { total_pages: 1 } })
    api.detail.mockResolvedValue({ data: { ...data, values: [...colors, { id: 'material', scope: 'BASE', field_key: 'material', value: 'PE', parent_id: null }],
      units: [{ id: 'local-meter', scope: 'BASE', unit_name: '米', unit_id: 'meter' }] }, etag: 'v1' })
    api.options.mockResolvedValue({ categories: [{ key: categoryKey, templates: [{ key: categoryKey, fields }] }] })
    api.publicOptions.mockResolvedValue({ category_key: categoryKey, template_key: categoryKey, scope: 'BASE',
      fields: fields.map(field => ({ ...field, source: field.key === 'color' ? 'product-colors' : 'fabric-materials' })), units: [],
      values: [...colors, { id: 'material', scope: 'BASE', field_key: 'material', value: 'PE', parent_id: null }],
    })
  }
  it.each([['TUBE', '管材类'], ['HARDWARE', '五金件'], ['PLASTIC', '塑料件类'], ['FABRIC_SEMI', '裁剪明细']] as const)('%s 仍按颜色名选择，不展开面料色卡色号', async (categoryKey, sectionTitle) => {
    prepare(categoryKey)
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.find('.color-options-table').exists()).toBe(false)
    const colors = wrapper.findAll('.attribute-value').filter(item => ['米白', '黑色'].includes(item.text()))
    expect(colors.map(item => item.text())).toEqual(['米白', '黑色'])
    await choose(wrapper, '米白')
    expect(line.material_selection?.attributes.color).toBe('米白')
    expect(line.material_selection?.product_color_id).toBeUndefined()
    expect(line.fabric_color_card).toBe('')
    expect(line.fabric_color_code).toBe('')
    wrapper.unmount()
  })
  it('同名不同色卡分行选择，保存完整颜色身份并同步面料回显', async () => {
    prepare()
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类' } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.color-options-table thead th').map(cell => cell.text())).toEqual(['选择', '色卡', '色号', '颜色'])
    expect(wrapper.findAll('.color-options-table tbody tr')).toHaveLength(3)
    await wrapper.findAll('.color-options-table tbody tr')[1]!.trigger('click')
    expect(line.material_selection).toMatchObject({ product_color_id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白', attributes: { color: '米白' } })
    expect(line).toMatchObject({ fabric_color_card: 'B色卡', fabric_color_code: '102', fabric_color_name: '米白' })
    expect(wrapper.findAll('.color-options-table input:checked')).toHaveLength(1)
    await choose(wrapper, 'PE')
    expect(line.material_selection?.product_color_id).toBe('color-b')
    await wrapper.findAll('.color-options-table tbody tr')[2]!.get('input').setValue(true)
    expect(line).toMatchObject({ fabric_color_card: '', fabric_color_code: '', fabric_color_name: '黑色' })
    expect(wrapper.findAll('.color-options-table tbody tr')[2]!.text()).toContain('——黑色')
    wrapper.unmount()
  })
  it('打样面料使用色卡色号颜色单选列表，回显及重选均保留完整颜色身份', async () => {
    prepare()
    sampleApi.options.mockImplementation(api.options.getMockImplementation()!)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    sampleApi.detail.mockImplementation(api.detail.getMockImplementation()!)
    sampleApi.publicOptions.mockImplementation(api.publicOptions.getMockImplementation()!)
    const line = reactive(blankLine('米'))
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE', processing_state: 'RAW',
      category_key: 'FABRIC', template_key: 'FABRIC', name: '布料', unit_id: 'meter', unit_name: '米', processing_stage: 'RAW', display_name: '布料 / B色卡 / 102 / 米白 / 米',
      attributes: { color: '米白' }, product_color_id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白' }
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类', source: 'sample' } })
    await flushPromises()
    expect(wrapper.find('.color-options-table').exists()).toBe(false)
    expect(wrapper.find('.attribute-groups--fabric-colors').exists()).toBe(false)
    const colors = wrapper.findAll('.attribute-group').find(group => group.get('legend').text() === '颜色')!
    const options = colors.findAll('.attribute-value')
    expect(options.map(option => option.text())).toEqual(['A色卡-101-米白', 'B色卡-102-米白', '黑色'])
    expect(colors.get('.attribute-value:has(input:checked)').text()).toBe('B色卡-102-米白')
    await options[0]!.get('input[type="radio"]').setValue(true)
    expect(colors.findAll('input:checked')).toHaveLength(1)
    expect(line.material_selection).toMatchObject({ product_color_id: 'color-a', color_card: 'A色卡', color_code: '101', color_name: '米白', attributes: { color: '米白' } })
    expect(line).toMatchObject({ fabric_color_card: 'A色卡', fabric_color_code: '101', fabric_color_name: '米白' })
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('历史同名颜色不猜色卡，不修改快照，重选后才补齐身份', async () => {
    prepare()
    const line = reactive(blankLine())
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE',
      category_key: 'FABRIC', template_key: 'FABRIC', name: '布料', unit_id: 'meter', processing_stage: 'RAW', display_name: '布料 / 米白 / 米',
      processing_state: 'RAW', attributes: { color: '米白' }, unit_name: '米' }
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类' } })
    await flushPromises()
    expect(wrapper.findAll('.color-options-table input:checked')).toHaveLength(0)
    expect(wrapper.get('.historical-value').text()).toContain('历史值，待重选')
    expect(line.material_selection?.product_color_id).toBeUndefined()
    await wrapper.findAll('.color-options-table tbody tr')[0]!.trigger('click')
    expect(line.material_selection?.product_color_id).toBe('color-a')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('已有三字段快照加载后保持身份，读取公共候选不覆盖原快照', async () => {
    prepare()
    const line = reactive(blankLine())
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE', processing_state: 'RAW',
      category_key: 'FABRIC', template_key: 'FABRIC', name: '布料', unit_id: 'meter', processing_stage: 'RAW', display_name: '布料 / B色卡 / 102 / 米白 / 米',
      attributes: { color: '米白' }, unit_name: '米', product_color_id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白' }
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类' } })
    await flushPromises()
    expect(wrapper.get('.color-options-table tr.selected').text()).toContain('B色卡102米白')
    await choose(wrapper, 'PE')
    expect(line.material_selection).toMatchObject({ product_color_id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白' })
    expect(line.material_selection_snapshot?.catalog_version).toBe('old')
    wrapper.unmount()
  })
  async function openColorDropdown(line = reactive(blankLine()), canEditCatalogAttributes = false) {
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类', presentation: 'dropdown', canEditCatalogAttributes },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    if (!line.material_catalog_id) await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    const colors = wrapper.findAll('.attribute-group').find(group => group.get('legend').text() === '颜色')!
    return { line, wrapper, colors }
  }
  it('BOM面料固定米，隐藏单位候选并提交本品名的米单位ID', async () => {
    prepare()
    const definitions = await api.options()
    definitions.categories[0].templates[0].fields.push({ key: 'unit', label: '可用单位', kind: 'unit' })
    api.publicOptions.mockRejectedValue(new Error('面料不应读取公共选项'))
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类', presentation: 'dropdown', fixedUnit: '米' },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('legend').map(item => item.text())).not.toContain('单位')
    expect(wrapper.findAll('.attribute-value').some(item => item.text() === '套')).toBe(false)
    expect(line.unit).toBe('米')
    expect(line.material_selection?.unit_id).toBe('meter')
    expect(api.publicOptions).not.toHaveBeenCalled()
    line.unit_consumption = '0.5'
    await choose(wrapper, 'PE')
    expect(line.unit).toBe('米')
    expect(line.material_selection?.unit_id).toBe('meter')
    expect(line.unit_consumption).toBe('0.5')
    wrapper.unmount()
  })
  it('BOM面料颜色单选占两列，只拼非空字段并按ID区分同名卡号且不收起外层', async () => {
    prepare()
    const { line, wrapper, colors } = await openColorDropdown()
    expect(wrapper.find('table').exists()).toBe(false)
    expect(wrapper.find('.el-select').exists()).toBe(false)
    expect(wrapper.find('.attribute-groups--fabric-colors').exists()).toBe(true)
    const options = colors.findAll('.group-values > label.attribute-value')
    expect(options.map(option => option.text())).toEqual(['A色卡-101-米白', 'B色卡-102-米白', '黑色'])
    expect(colors.findAll('input[type="search"]')).toHaveLength(1)
    for (const [index, id, card, code] of [[0, 'color-a', 'A色卡', '101'], [1, 'color-b', 'B色卡', '102']] as const) {
      await options[index]!.get('input[type="radio"]').setValue(true)
      expect(colors.findAll('input:checked')).toHaveLength(1)
      expect(line.material_selection).toMatchObject({ product_color_id: id, color_card: card, color_code: code, color_name: '米白', attributes: { color: '米白' } })
      expect(wrapper.get('.material-name-trigger').attributes('aria-expanded')).toBe('true')
    }
    await options[2]!.get('input[type="radio"]').setValue(true)
    expect(line.material_selection?.product_color_id).toBe('color-c')
    expect(line).toMatchObject({ fabric_color_card: '', fabric_color_code: '', fabric_color_name: '黑色' })
    expect(line.material_selection_snapshot).toBeUndefined()
    wrapper.unmount()
  })
  it('BOM面料颜色单选回显历史ID，重选只改草稿而不写历史快照', async () => {
    prepare()
    const line = reactive(blankLine())
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE', processing_state: 'RAW',
      category_key: 'FABRIC', template_key: 'FABRIC', name: '布料', unit_id: 'meter', processing_stage: 'RAW', display_name: '布料 / B色卡 / 102 / 米白 / 米',
      attributes: { color: '米白' }, unit_name: '米', product_color_id: 'color-b', color_card: 'B色卡', color_code: '102', color_name: '米白' }
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const { wrapper, colors } = await openColorDropdown(line)
    expect(colors.get('.attribute-value:has(input:checked)').text()).toBe('B色卡-102-米白')
    expect(wrapper.find('table').exists()).toBe(false)
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    await colors.findAll('.attribute-value')[0]!.get('input[type="radio"]').setValue(true)
    expect(line.material_selection?.product_color_id).toBe('color-a')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('BOM面料搜索色卡、色号和颜色，过滤不丢已选身份及历史快照', async () => {
    prepare()
    const { wrapper, colors, line } = await openColorDropdown()
    await colors.findAll('.attribute-value')[1]!.get('input[type="radio"]').setValue(true)
    const selection = JSON.stringify(line.material_selection)
    const search = colors.get('input[type="search"]')
    for (const query of ['A色卡', '101']) {
      await search.setValue(query)
      expect(colors.findAll('.attribute-value').map(item => item.text())).toEqual(['A色卡-101-米白'])
      expect(JSON.stringify(line.material_selection)).toBe(selection)
    }
    await search.setValue('米白')
    expect(colors.findAll('.attribute-value')).toHaveLength(2)
    await search.setValue('不存在')
    expect(colors.text()).toContain('无匹配选项')
    expect(colors.text()).not.toContain('暂无已有选项')
    expect(JSON.stringify(line.material_selection)).toBe(selection)
    await search.setValue('')
    expect(colors.get('.attribute-value.selected').text()).toBe('B色卡-102-米白')
    wrapper.unmount()
  })
  it('BOM面料颜色单选不猜历史同名色卡，缺身份时待重选且不新增候选', async () => {
    prepare()
    const line = reactive(blankLine())
    line.material_catalog_id = 'A'
    line.material_selection_snapshot = { schema_version: 1, catalog_id: 'A', catalog_version: 'old', scope: 'BASE', processing_state: 'RAW',
      category_key: 'FABRIC', template_key: 'FABRIC', name: '布料', unit_id: 'meter', processing_stage: 'RAW', display_name: '布料 / 米白 / 米',
      attributes: { color: '米白' }, unit_name: '米' }
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const { wrapper, colors } = await openColorDropdown(line)
    expect(colors.find('input:checked').exists()).toBe(false)
    expect(colors.findAll('.attribute-value')).toHaveLength(3)
    expect(wrapper.get('.historical-value').text()).toContain('米白（历史值，待重选）')
    expect(line.material_selection?.product_color_id).toBeUndefined()
    await colors.findAll('.attribute-value')[1]!.get('input[type="radio"]').setValue(true)
    expect(line.material_selection?.product_color_id).toBe('color-b')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('回车按唯一色号选颜色，同名不同卡须点选，新增纯文本颜色保留空颜色主档编号', async () => {
    prepare()
    const { data, etag } = await api.detail('A')
    api.detail.mockResolvedValue({ data: { ...data, values: [...data.values, {
      id: 'disabled-color', product_color_id: 'disabled-master', scope: 'BASE', field_key: 'color', value: '停用色', selectable: false,
    }] }, etag })
    const { wrapper, colors, line } = await openColorDropdown(undefined, true)
    expect(colors.text()).not.toContain('停用色')
    const input = colors.get('input[type="search"]')
    await input.setValue('米白')
    await input.trigger('keydown.enter')
    expect(line.material_selection?.attributes.color).toBeUndefined()
    expect(api.addValue).not.toHaveBeenCalled()
    await input.setValue('102')
    await input.trigger('keydown.enter')
    expect(line.material_selection).toMatchObject({ product_color_id: 'color-b', color_card: 'B色卡', color_code: '102' })
    expect(colors.find('[role="status"]').exists()).toBe(false)
    api.addValue.mockResolvedValueOnce({ data: { ...data, updated_at: 'v2', values: [...data.values,
      { id: '本品名的档案行ID', scope: 'BASE', field_key: 'color', value: '珊瑚红', product_color_id: null, color_name: '珊瑚红', color_card: '', color_code: '' }] }, etag: 'v2' })
    await input.setValue('珊瑚红')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.addValue).toHaveBeenCalledWith('A', { scope: 'BASE', field_key: 'color', value: '珊瑚红' }, 'v1')
    expect(line.material_selection).toMatchObject({ attributes: { color: '珊瑚红' }, product_color_id: null, color_name: '珊瑚红', color_card: '', color_code: '' })
    expect(colors.get('.attribute-value.selected').text()).toBe('珊瑚红')
    wrapper.unmount()
  })
})
describe('通用面板持续选料和历史选择', () => {
  it('候选来自公共配置，所选品名未使用的属性仍可选择', async () => {
    const { wrapper, line } = await start()
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '公共铝')
    expect(api.publicOptions).toHaveBeenLastCalledWith({ category_key: 'TUBE', template_key: 'TUBE', scope: 'BASE' })
    expect(line.material_catalog_id).toBe('B')
    expect(line.material_selection?.attributes.material).toBe('公共铝')
    wrapper.unmount()
  })
  it('维护刷新失败不退回旧候选或改草稿，重新读取会重试失败请求', async () => {
    const { wrapper, line } = await start()
    await choose(wrapper, '铁')
    const before = JSON.stringify(line.material_selection)
    api.publicOptions.mockRejectedValueOnce(new Error('公共配置不可用'))
    await wrapper.setProps({ refreshKey: 1 })
    await flushPromises()
    expect(wrapper.findAll('.attribute-group')).toHaveLength(0)
    expect(wrapper.get('[role="alert"]').text()).toContain('公共配置不可用')
    expect(JSON.stringify(line.material_selection)).toBe(before)
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(api.publicOptions).toHaveBeenCalledTimes(3)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('.attribute-group')).toHaveLength(4)
    expect(JSON.stringify(line.material_selection)).toBe(before)
    wrapper.unmount()
  })
  it('公共单位尚未关联当前品名时仍提交公共ID并显示所选名称', async () => {
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), units: [{ id: 'public-meter', unit_name: '米' }] })
    const { wrapper, line } = await start()
    await choose(wrapper, '米')
    expect(line.material_selection?.unit_id).toBe('public-meter')
    expect(line.unit).toBe('米')
    wrapper.unmount()
  })
  it('历史快照载入后实际选属性使用已加载目录版本，不改历史快照', async () => {
    const { wrapper, line } = await history()
    const snapshot = JSON.parse(JSON.stringify(line.material_selection_snapshot))
    await choose(wrapper, '铁')
    expect(line.material_selection?.catalog_version).toBe(catalog.updated_at)
    expect(line.material_selection_snapshot).toEqual(snapshot)
  })
  it('只重开或改数量不升级历史选择版本，显式重读也不偷换已有草稿版本', async () => {
    const { wrapper, line } = await history()
    line.material_quantity = '12.75'
    const selection = JSON.parse(JSON.stringify(line.material_selection))
    api.detail.mockResolvedValueOnce({ data: { ...catalog, updated_at: '2026-10-30T00:00:00Z' } })
    await wrapper.setProps({ refreshKey: 1 })
    await flushPromises()
    expect(line.material_selection).toEqual(selection)
    expect(line.material_selection_snapshot?.catalog_version).toBe('2026-10-28T00:00:00Z')
    expect(line.material_quantity).toBe('12.75')
  })
  it('已加载后目录另有变化，不在选择或同步时发起刷新以绕过并发版本', async () => {
    const { wrapper, line } = await history()
    api.detail.mockResolvedValue({ data: { ...catalog, updated_at: '未来的另一版本' } })
    await choose(wrapper, '铁')
    expect(api.detail).toHaveBeenCalledTimes(1)
    expect(line.material_selection?.catalog_version).toBe(catalog.updated_at)
  })
  it('切品名读取失败后不允许用旧品名候选构造另一选择', async () => {
    const { wrapper, line } = await start()
    await choose(wrapper, '铁')
    const selection = JSON.parse(JSON.stringify(line.material_selection))
    api.detail.mockRejectedValueOnce(new Error('B读取失败'))
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-group')).toHaveLength(0)
    expect(line.material_catalog_id).toBe('A')
    expect(line.material_selection).toEqual(selection)
  })
  it('迟到的品名详情不覆盖当前成功响应，版本和品名必须匹配', async () => {
    const { wrapper, line } = await start()
    let finishA!: (value: unknown) => void
    api.detail.mockImplementationOnce(() => new Promise(resolve => { finishA = resolve }))
    api.detail.mockResolvedValueOnce({ data: { ...catalog, id: 'B', name: '铁管B', updated_at: 'B版本' } })
    const vm = wrapper.vm as unknown as { pickName: (id: string) => Promise<void> }
    const late = vm.pickName('A')
    await vm.pickName('B')
    finishA({ data: catalog })
    await late
    await flushPromises()
    await choose(wrapper, '铁')
    expect(line.material_catalog_id).toBe('B')
    expect(line.material_selection?.catalog_version).toBe('B版本')
  })
  it('详情ID不匹配请求品名时不接纳响应或改草稿', async () => {
    const { wrapper, line } = await start()
    const selection = JSON.parse(JSON.stringify(line.material_selection))
    api.detail.mockResolvedValueOnce({ data: catalog })
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-group')).toHaveLength(0)
    expect(line.material_catalog_id).toBe('A')
    expect(line.material_selection).toEqual(selection)
    expect(wrapper.get('[role="alert"]').text()).toContain('品名')
  })
  it('逐组选择不收起，并保留形状规格关联', async () => {
    const { wrapper, line } = await start()
    await choose(wrapper, '铁')
    await choose(wrapper, '方管')
    await choose(wrapper, '25*25')
    await choose(wrapper, '根')
    expect(wrapper.findAll('.attribute-group')).toHaveLength(4)
    expect(line.material_selection?.attributes).toEqual({ material: '铁', shape: '方管', section_size: '25*25' })
    expect(line.material_selection?.unit_id).toBe('root')
    await choose(wrapper, '圆管')
    expect(line.material_selection?.attributes.section_size).toBeUndefined()
    expect(wrapper.text()).not.toContain('25*25')
  })
  it('切换品名清除失效属性及单位，不影响其他BOM数据', async () => {
    const { wrapper, line } = await start()
    line.notes = '保留备注'
    await choose(wrapper, '方管')
    await choose(wrapper, '根')
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual({})
    expect(line.material_selection?.unit_id).toBeUndefined()
    expect(line.notes).toBe('保留备注')
  })
  it('维护入口只发出事件，已选草稿仍保留', async () => {
    const { wrapper, line } = await start()
    await choose(wrapper, '铁')
    await wrapper.get('.maintain-link').trigger('click')
    expect(wrapper.emitted('maintain')).toHaveLength(1)
    expect(line.material_selection?.attributes.material).toBe('铁')
  })
  it('换数量单位只清显式总量，保留旧采购单耗及制造单耗', async () => {
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), units: [{ id: 'root', unit_name: '根' }, { id: 'kg', unit_name: '公斤' }] })
    const { wrapper, line } = await start()
    await choose(wrapper, '根')
    line.material_quantity = '12.5'
    line.purchase_consumption = '7'
    line.unit_consumption = '2'
    await choose(wrapper, '公斤')
    expect(line.material_quantity).toBeNull()
    expect(line.unit).toBe('公斤')
    expect(line.purchase_consumption).toBe('7')
    expect(line.unit_consumption).toBe('2')
  })
  it('详情读取失败显示错误且保留当前草稿', async () => {
    const { wrapper, line } = await start()
    await choose(wrapper, '铁')
    api.detail.mockRejectedValueOnce(new Error('网络不可用'))
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('网络不可用')
    expect(line.material_catalog_id).toBe('A')
    expect(line.material_selection?.attributes.material).toBe('铁')
  })
})


describe('固定单位与公共选料面板隔离', () => {
  it('通用面板按固定根选料，不显示品名任意单位，未配置根时随原选项机制提交根', async () => {
    api.detail.mockResolvedValue({ data: { ...catalog, units: [{ id: 'kg', scope: 'BASE', unit_id: 'kg', unit_name: '公斤' }] } })
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), units: [{ id: 'kg', unit_name: '公斤' }] })
    const line = reactive(blankLine('根'))
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '管材类', fixedUnit: '根' } })
    await flushPromises()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '铁')
    expect(line.unit).toBe('根')
    expect(line.material_selection?.unit_name).toBe('根')
    expect(line.material_selection?.unit_id).toBeUndefined()
    expect(wrapper.text()).not.toContain('公斤')
    expect(wrapper.findAll('legend').map(item => item.text())).not.toContain('本次数量单位')
    wrapper.unmount()
  })
  it('只读打开不改历史材料快照，公共默认调用仍保留单位候选', async () => {
    const { wrapper, line } = await history()
    const before = JSON.stringify(line.material_selection_snapshot)
    await wrapper.setProps({ fixedUnit: '根' })
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(before)
    wrapper.unmount()
    api.detail.mockResolvedValueOnce({ data: { ...catalog, units: [{ id: 'meter-option', scope: 'BASE', unit_id: 'meter', unit_name: '米' }] } })
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), units: [{ id: 'meter', unit_name: '米' }] })
    const plain = await start()
    expect(plain.wrapper.findAll('legend').map(item => item.text())).toContain('本次数量单位')
    await choose(plain.wrapper, '米')
    expect(plain.line.unit).toBe('米')
    expect(plain.line.material_selection?.unit_id).toBe('meter')
    plain.wrapper.unmount()
  })
})

const PopoverStub = defineComponent({
  name: 'ElPopover',
  props: { visible: Boolean },
  emits: ['update:visible'],
  setup(props, { emit, slots }) {
    return () => h('div', [
      h('div', { onClick: () => emit('update:visible', !props.visible) }, slots.reference?.()),
      props.visible ? h('div', { class: 'popover-content' }, slots.default?.()) : null,
    ])
  },
})

describe('BOM 部位裁片品名及自有属性', () => {
  const componentCatalog: MaterialCatalog = { ...catalog, id: 'part', name: '椅面', category_key: 'FABRIC_SEMI', template_key: 'FABRIC_SEMI', values: [], units: [] }
  beforeEach(() => {
    api.options.mockResolvedValue({ categories: [{ key: 'FABRIC_SEMI', templates: [{ key: 'FABRIC_SEMI', fields: [
      { key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
      { key: 'size', label: '加工后尺寸', kind: 'dimension' }, { key: 'specification', label: '规格描述', kind: 'text' },
      { key: 'fabric_spec', label: '面料规格', kind: 'text' }, { key: 'width', label: '门幅', kind: 'text' },
      { key: 'model', label: '款号', kind: 'text' }, { key: 'process', label: '做法', kind: 'text' },
      { key: 'unit', label: '可用单位', kind: 'unit' },
    ] }] }] })
    api.list.mockResolvedValue({ data: [componentCatalog], meta: { total_pages: 1 } })
    api.detail.mockResolvedValue({ data: { ...componentCatalog, values: [
      { id: 'local-size', scope: 'BASE', field_key: 'size', value: '50×60cm', parent_id: null },
      { id: 'local-model', scope: 'BASE', field_key: 'model', value: '款号 A', parent_id: null },
      { id: 'local-process', scope: 'BASE', field_key: 'process', value: '双线', parent_id: null },
    ] }, etag: 'v2' })
    api.publicOptions.mockResolvedValue({ category_key: 'FABRIC_SEMI', template_key: 'FABRIC_SEMI', scope: 'BASE', fields: [],
      values: [
        { id: 'color', scope: 'BASE', field_key: 'color', value: '公共蓝色', parent_id: null },
        { id: 'size', scope: 'BASE', field_key: 'size', value: '50×60cm', parent_id: null },
        { id: 'material', scope: 'BASE', field_key: 'material', value: '公共涤纶', parent_id: null },
        { id: 'model', scope: 'BASE', field_key: 'model', value: '款号 A', parent_id: null },
        { id: 'process', scope: 'BASE', field_key: 'process', value: '双线', parent_id: null },
      ], units: [{ id: 'set', unit_name: '套' }] })
  })
  it.each(['SEWN_PART', 'CUT_PIECE'] as const)('%s 在原属性弹层选择本品名属性，尺寸与 BOM 单位按类型保存', async kind => {
    const line = reactive({ ...blankLine(kind === 'SEWN_PART' ? '个' : '套'), component_kind: kind,
      specification: '独立尺寸', parent_part_id: kind === 'CUT_PIECE' ? 'parent' : null,
      fabric_source_line_id: kind === 'CUT_PIECE' ? 'fabric' : null, notes: '原备注' })
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '裁剪明细', presentation: 'dropdown', componentReference: true, showLabel: false },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('legend').map(item => item.text())).toEqual(['规格', '加工后尺寸', '款号', '做法'])
    expect(wrapper.find('.craft-field').exists()).toBe(false)
    await choose(wrapper, '50×60cm')
    expect(line.specification).toBe(kind === 'SEWN_PART' ? '50×60cm' : '独立尺寸')
    await choose(wrapper, '款号 A')
    line.specification = '修改后的实际尺寸'
    await choose(wrapper, '双线')
    const vm = wrapper.vm as unknown as { choose: (key: string, value: string) => void }
    vm.choose('color', '公共蓝色')
    vm.choose('material', '公共涤纶')
    expect(line.specification).toBe('修改后的实际尺寸')
    expect(line.material_selection).toEqual({ catalog_version: componentCatalog.updated_at, scope: 'BASE', processing_state: 'PROCESSED',
      attributes: { size: '50×60cm', model: '款号 A', process: '双线' }, unit_name: kind === 'SEWN_PART' ? '个' : '套' })
    expect(line.fabric_source_line_id).toBe(kind === 'CUT_PIECE' ? 'fabric' : null)
    expect(line.parent_part_id).toBe(kind === 'CUT_PIECE' ? 'parent' : null)
    expect(line.notes).toBe('原备注')
    await wrapper.get('.material-name-trigger').trigger('click')
    expect(wrapper.text()).toBe('椅面')
    expect(wrapper.get('.material-name-trigger').attributes('title')).toContain('双线')
    expect(wrapper.get('.material-name-trigger').attributes('title')).not.toContain('公共蓝色')
    expect(wrapper.get('.material-name-trigger').attributes('title')).toContain('50×60cm')
    wrapper.unmount()
  })
  it('重开旧引用不清洗快照，旧布料属性不冒充来源；显式改独立属性才只提交自身属性', async () => {
    const line = reactive({ ...blankLine('个'), component_kind: 'SEWN_PART' as const, material_catalog_id: 'part', part_name: '椅面', specification: '手填尺寸' })
    line.material_selection_snapshot = { selection_kind: 'BOM_COMPONENT_REFERENCE', catalog_id: 'part', catalog_version: 'v1', name: '椅面',
      processing_state: 'PROCESSED', scope: 'BASE', attributes: { material: '错误自身材质', color: '错误自身颜色', fabric_spec: '错误自身布规格', width: '错误自身门幅', size: '旧尺寸' }, unit_name: '个' } as never
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '裁剪明细', presentation: 'dropdown', componentReference: true },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    expect(wrapper.text()).toContain('旧尺寸（已保存值）')
    expect(wrapper.text()).not.toContain('错误自身')
    expect(wrapper.get('.material-name-trigger').attributes('title')).not.toContain('错误自身')
    expect(line.material_selection).toBeUndefined()
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    await choose(wrapper, '双线')
    expect(line.material_selection?.attributes).toEqual({ size: '旧尺寸', process: '双线' })
    expect(line.specification).toBe('手填尺寸')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    wrapper.unmount()
  })
  it('品名详情读取失败不更换品名或来源，重试成功后可选择', async () => {
    api.detail.mockRejectedValueOnce(new Error('品名详情读取失败'))
    const line = reactive({ ...blankLine('片'), component_kind: 'CUT_PIECE' as const, part_name: '原裁片', specification: '20×30cm', fabric_source_line_id: 'fabric' })
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '裁剪明细', componentReference: true } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('品名详情读取失败')
    expect(line.material_catalog_id).toBeFalsy()
    expect(line).toMatchObject({ part_name: '原裁片', specification: '20×30cm', fabric_source_line_id: 'fabric' })
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(line.material_catalog_id).toBe('part')
    wrapper.unmount()
  })
  it('部位规格仅读本品名 BASE 候选，规格置首，只读时空属性不占位', async () => {
    api.detail.mockResolvedValue({ data: { ...componentCatalog, values: [
      { id: 'local-spec', scope: 'BASE', field_key: 'specification', value: '190D', parent_id: null },
      { id: 'local-only', scope: 'BASE', field_key: 'specification', value: '300D', parent_id: null },
      { id: 'wrong-scope', scope: 'SPRAY', field_key: 'specification', value: '不应出现', parent_id: null },
      { id: 'source-only', scope: 'BASE', field_key: 'material', value: '不应显示材质', parent_id: null },
      { id: 'placeholder', scope: 'BASE', field_key: 'size', value: '/', parent_id: null },
    ] }, etag: 'v2' })
    api.publicOptions.mockResolvedValue({ category_key: 'FABRIC_SEMI', template_key: 'FABRIC_SEMI', scope: 'BASE', fields: [], units: [], values: [
      { id: 'same', scope: 'BASE', field_key: 'specification', value: '190D', parent_id: null },
      { id: 'public', scope: 'BASE', field_key: 'specification', value: '公共规格', parent_id: null },
    ] })
    const line = reactive({ ...blankLine('套'), component_kind: 'SEWN_PART' as const, fabric_source_line_id: 'face-fabric', specification: '' })
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '裁剪明细', componentReference: true } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('legend').map(item => item.text())).toEqual(['规格'])
    expect(wrapper.findAll('.attribute-value').map(item => item.text())).toEqual(['190D', '300D'])
    expect(api.publicOptions).not.toHaveBeenCalled()
    await choose(wrapper, '300D')
    expect(line).toMatchObject({ specification: '300D', unit: '套', fabric_source_line_id: 'face-fabric' })
    expect(line.material_selection?.attributes).toEqual({ specification: '300D' })
    wrapper.unmount()
  })
})

describe('既有候选、历史回显和 BOM 弹层交互', () => {
  it('仅BOM管材下拉隐藏基础长度，样品面板及历史长度保留', async () => {
    api.options.mockResolvedValue({ categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', fields: [
      { key: 'material', label: '材质', kind: 'text' }, { key: 'length', label: '长度', kind: 'text' },
    ] }] }] })
    const { wrapper, line } = await history()
    line.material_selection!.attributes.length = '6000'
    line.material_selection_snapshot!.attributes.length = '6000'
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    expect(wrapper.findAll('legend').map(item => item.text())).toContain('长度')
    await wrapper.setProps({ presentation: 'dropdown' })
    expect((wrapper.vm as unknown as { fields: Array<{ key: string }> }).fields.map(field => field.key)).not.toContain('length')
    expect(line.material_selection?.attributes.length).toBe('6000')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    await wrapper.setProps({ presentation: 'panel' })
    expect(wrapper.findAll('legend').map(item => item.text())).toContain('长度')
    wrapper.unmount()
  })

  it('属性没有输入或新增入口，程序选择也受公共候选约束', async () => {
    const { wrapper, line } = await start()
    expect(wrapper.findAll('.attribute-group input:not([type="radio"])')).toHaveLength(0)
    expect(wrapper.find('.new-value').exists()).toBe(false)
    expect(line.material_selection?.attributes.material).toBeUndefined()
    const vm = wrapper.vm as unknown as { choose: (key: string, value: string) => void }
    vm.choose('material', '未维护材质')
    expect(line.material_selection?.attributes.material).toBeUndefined()
    await choose(wrapper, '公共铝')
    expect(line.material_selection?.attributes.material).toBe('公共铝')
    wrapper.unmount()
  })

  it('默认面板也过滤旧占位候选', async () => {
    const placeholders = [' ', '/', '-', '—']
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), values: [
      ...publicOptions().values,
      ...placeholders.map((value, index) => ({ id: `placeholder-${index}`, scope: 'BASE', field_key: 'material', value, parent_id: null })),
    ] })
    const { wrapper, line } = await start()
    const material = wrapper.findAll('.attribute-group').find(item => item.get('legend').text() === '材质')!
    expect(material.findAll('.attribute-value').map(item => item.text())).toEqual(['铁', '公共铝'])
    const vm = wrapper.vm as unknown as { choose: (key: string, value: string) => void }
    for (const value of placeholders) vm.choose('material', value)
    expect(line.material_selection?.attributes.material).toBeUndefined()
    wrapper.unmount()
  })

  it('缺失的历史值只提示待重选，不能作为新候选选择', async () => {
    const { wrapper, line } = await history()
    const snapshot = JSON.stringify(line.material_selection_snapshot)
    const selection = JSON.stringify(line.material_selection)
    expect(wrapper.get('.historical-value').text()).toBe('历史材质（历史值，待重选）')
    expect(wrapper.get('.historical-value').find('input').exists()).toBe(false)
    const vm = wrapper.vm as unknown as { choose: (key: string, value: string) => void }
    vm.choose('material', '历史材质')
    expect(JSON.stringify(line.material_selection_snapshot)).toBe(snapshot)
    expect(JSON.stringify(line.material_selection)).toBe(selection)
    wrapper.unmount()
  })

  it('品名与多项属性持续选择，完成或外部收起后仍显示已选品名', async () => {
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, {
      props: { line, sectionTitle: '管材类', presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } },
    })
    await flushPromises()
    expect(wrapper.find('.material-selection').exists()).toBe(false)
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.material-name-trigger').attributes('aria-expanded')).toBe('true')
    expect(wrapper.text()).toContain('请先选择截面形状')
    await choose(wrapper, '铁')
    await choose(wrapper, '方管')
    await choose(wrapper, '25*25')
    expect(wrapper.get('.material-name-trigger').attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('.maintain-link')).toHaveLength(0)
    expect(wrapper.find('.selection-hint').exists()).toBe(false)
    expect(wrapper.get('.selection-footer').text()).toBe('完成选择')
    expect(wrapper.findAll('.selection-footer button')).toHaveLength(1)
    expect(wrapper.findAll('.attribute-group input[type="search"]').map(input => input.attributes('aria-label'))).toEqual(['搜索材质', '搜索形状', '搜索规格', '搜索本次数量单位'])
    await wrapper.get('.selection-footer .erp-list-button').trigger('click')
    expect(wrapper.find('.material-selection').exists()).toBe(false)
    expect(wrapper.get('.material-name-trigger').text()).toBe('铁管A')
    expect(line.material_selection?.attributes).toEqual({ material: '铁', shape: '方管', section_size: '25*25' })
    await wrapper.get('.material-name-trigger').trigger('click')
    wrapper.findComponent(PopoverStub).vm.$emit('update:visible', false)
    await flushPromises()
    expect(wrapper.find('.material-selection').exists()).toBe(false)
    expect(wrapper.get('.material-name-trigger').text()).toBe('铁管A')
    expect(wrapper.emitted('maintain')).toBeUndefined()
    expect(line.material_selection?.attributes.material).toBe('铁')
    wrapper.unmount()
  })
})

function mockSprayCatalog(categoryKey: 'TUBE' | 'HARDWARE', enabled = true) {
  const data: MaterialCatalog = { ...catalog, category_key: categoryKey, template_key: categoryKey, spray_enabled: enabled,
    values: [...catalog.values,
      { id: 'white', scope: 'BASE', field_key: 'color', value: '普通白', parent_id: null },
      { id: 'thickness', scope: 'BASE', field_key: 'thickness', value: '1', parent_id: null },
      ...['喷塑黑', '喷塑白'].map(value => ({ id: value, scope: 'SPRAY' as const, field_key: 'color', value, parent_id: null }))] }
  api.detail.mockImplementation(async (id: string) => ({ data: { ...data, id }, etag: 'v1' }))
  api.options.mockResolvedValue({ categories: [{ key: categoryKey, templates: [{ key: categoryKey, supports_spray: true, fields: [
    { key: 'color', label: '颜色', kind: 'text' },
  ] }] }] })
  api.publicOptions.mockImplementation(async ({ scope }: { scope: 'BASE' | 'SPRAY' }) => ({
    category_key: categoryKey, template_key: categoryKey, scope, fields: [], units: [],
    values: (scope === 'BASE' ? ['普通白'] : ['喷塑黑', '喷塑白']).map(value => ({ id: value, scope, field_key: 'color', value, parent_id: null })),
  }))
  return data
}

function mockTubeChoices() {
  const data = mockSprayCatalog('TUBE')
  api.options.mockResolvedValue({ categories: [{ key: 'TUBE', templates: [{ key: 'TUBE', supports_spray: true, fields: [
    { key: 'material', label: '材质', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
    { key: 'shape', label: '形状', kind: 'shape' }, { key: 'section_size', label: '规格', kind: 'dimension' },
    { key: 'thickness', label: '厚度', kind: 'text' },
  ] }] }] })
  api.publicOptions.mockImplementation(async ({ scope }: { scope: 'BASE' | 'SPRAY' }) => scope === 'BASE' ? {
    ...publicOptions(), values: [...publicOptions().values,
      { id: 'white', scope, field_key: 'color', value: '普通白', parent_id: null },
      { id: 'thickness', scope, field_key: 'thickness', value: '1', parent_id: null },
    ],
  } : {
    category_key: 'TUBE', template_key: 'TUBE', scope, fields: [], units: [],
    values: [{ id: 'spray-black', scope, field_key: 'color', value: '喷塑黑', parent_id: null }],
  })
  return data
}

async function openTubePicker(line = reactive(blankLine('根')), canEditCatalogAttributes = false, canAddCatalogName = false) {
  const wrapper = mount(MaterialSelectionPanel, {
    attachTo: document.body,
    props: { line, sectionTitle: '管材类', presentation: 'dropdown', fixedUnit: '根', canEditCatalogAttributes, canAddCatalogName },
    global: { stubs: { ElPopover: PopoverStub } },
  })
  await flushPromises()
  await wrapper.get('.material-name-trigger').trigger('click')
  return { wrapper, line }
}

describe('BOM下拉品名回车选择及新增', () => {
  it.each([
    ['面料类', 'FABRIC', 'FABRIC', 'AUXILIARY_GENERAL', '网布'],
    ['辅料类', 'AUXILIARY', 'TAPE', 'COTTON', '棉类'],
    ['包材类', 'PACKAGING', 'CARTON', 'BAG', '塑料袋'],
  ] as const)('%s必须先选择模板，再回车建档并显示对应属性', async (sectionTitle, category, first, chosen, label) => {
    const fixedUnit = category === 'FABRIC' ? '米' : undefined
    const line = reactive(blankLine())
    api.options.mockResolvedValue({ categories: [{ key: category, templates: [
      { key: first, label: '其他模板', fields: [] },
      { key: chosen, label, fields: [{ key: 'material', label: '材质', kind: 'text' }] },
    ] }] })
    api.list.mockResolvedValue({ data: [], meta: { total: 0, total_pages: 1 } })
    const wrapper = mount(MaterialSelectionPanel, {
      props: { line, sectionTitle, presentation: 'dropdown', canAddCatalogName: true, canEditCatalogAttributes: true, fixedUnit },
      global: { stubs: { ElPopover: PopoverStub } },
    })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    const input = wrapper.get('[aria-label="筛选品名"]')
    const search = async (value: string) => {
      await input.setValue(value)
      await input.trigger('keydown.enter')
      await flushPromises()
    }
    await search('新品名')
    const template = () => wrapper.get<HTMLSelectElement>('[aria-label="新品名模板"]')
    expect(template().element.value).toBe('')
    await template().setValue(first)
    await search('另一个品名')
    expect(template().element.value).toBe('')
    expect(api.create).not.toHaveBeenCalled()
    await template().setValue(chosen)
    api.create.mockResolvedValueOnce({ data: { ...catalog, name: '另一个品名', category_key: category, template_key: chosen,
      values: [], units: fixedUnit ? [{ id: 'allowed', scope: 'BASE', unit_id: 'meter', unit_name: fixedUnit }] : [] }, etag: 'v1' })
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ category_key: category, template_key: chosen,
      units: fixedUnit ? [{ id: expect.any(String), scope: 'BASE', unit_name: fixedUnit }] : [] }))
    expect(line.part_name).toBe('另一个品名')
    expect(wrapper.get('.name-option.selected').text()).toBe('另一个品名')
    expect(wrapper.get('[aria-label="搜索材质"]').attributes('placeholder')).toBe('搜索或新增材质')
    wrapper.unmount()
  })

  it('查无匹配才建管材品名，连按回车只建一次，选中后可用返回的版本继续加材质', async () => {
    const { wrapper, line } = await openTubePicker(undefined, true, true)
    const input = wrapper.get('[aria-label="筛选品名"]')
    const created = { ...catalog, id: 'new', name: '异形管', values: [], updated_at: 'created' }
    let finishSearch!: () => void
    api.list.mockImplementationOnce(() => new Promise(resolve => {
      finishSearch = () => resolve({ data: [], meta: { total_pages: 1 } })
    }))
    let finishCreate!: () => void
    api.create.mockImplementationOnce(() => new Promise(resolve => {
      finishCreate = () => resolve({ data: created, etag: 'created-tag' })
    }))
    await input.setValue('异形管')
    await input.trigger('keydown.enter')
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: '异形管' }))
    expect(api.create).not.toHaveBeenCalled()
    finishSearch()
    await flushPromises()
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({
      category_key: 'TUBE', template_key: 'TUBE', name: '异形管', values: [],
      units: [{ id: expect.any(String), scope: 'BASE', unit_name: '根' }],
    }))
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.create).toHaveBeenCalledTimes(1)
    finishCreate()
    await flushPromises()
    expect(line).toMatchObject({ material_catalog_id: 'new', part_name: '异形管', unit: '根',
      material_selection: { catalog_version: 'created', unit_id: 'root' } })
    api.addValue.mockResolvedValueOnce({ data: { ...created, updated_at: 'updated',
      values: [{ id: 'val', scope: 'BASE', field_key: 'material', value: '铝', parent_id: null }] }, etag: 'updated-tag' })
    const material = wrapper.get('[data-field="material"] input[type="search"]')
    await material.setValue('铝')
    await material.trigger('keydown.enter')
    await flushPromises()
    expect(api.addValue).toHaveBeenCalledWith('new', { scope: 'BASE', field_key: 'material', value: '铝' }, 'created-tag')
    expect(line.material_selection?.attributes.material).toBe('铝')
    wrapper.unmount()
  })

  it('用归档旧名搜到唯一保留档案时回车也不代选，仍可点选', async () => {
    const { wrapper, line } = await openTubePicker(undefined, false, true)
    api.list.mockResolvedValueOnce({ data: [{ ...catalog, via_archived_name: true }], meta: { total_pages: 1 } })
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('旧铁管')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(line.material_catalog_id).toBeFalsy()
    expect(api.create).not.toHaveBeenCalled()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(line.material_catalog_id).toBe('A')
    wrapper.unmount()
  })

  it.each([
    { query: '铁管A', names: [{ ...catalog, id: 'B', name: '铁管AB' }, catalog], auto: true },
    { query: '铁管a', names: [catalog], auto: true },
    { query: '铁管', names: [catalog], auto: false },
    { query: '铁管', names: [catalog, { ...catalog, id: 'B', name: '铁管B' }], auto: false },
  ])('搜索 $query 时只有完全一样的自动选中，相近的等人选 (自动 $auto)', async ({ query, names, auto }) => {
    const { wrapper, line } = await openTubePicker(undefined, false, true)
    api.list.mockResolvedValueOnce({ data: names, meta: { total_pages: 1 } })
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue(query)
    await input.trigger('keydown.enter')
    await flushPromises()
    if (!auto) {
      expect(line.material_catalog_id).toBeFalsy()
      expect(wrapper.findAll('.name-option')).toHaveLength(names.length)
      await wrapper.findAll('.name-option')[0]!.trigger('click')
      await flushPromises()
    }
    expect(line.material_catalog_id).toBe('A')
    expect(api.create).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it.each(['搜索失败', '新增失败', '仅能编辑属性', '输入法组词中'])('%s时不误建品名，保留已选品名和属性', async reason => {
    const { wrapper, line } = await openTubePicker(undefined, reason === '仅能编辑属性', reason !== '仅能编辑属性')
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '铁')
    if (reason === '搜索失败') api.list.mockRejectedValueOnce(new Error(reason))
    else api.list.mockResolvedValue({ data: [], meta: { total_pages: 1 } })
    if (reason === '新增失败') api.create.mockRejectedValueOnce(new Error(reason))
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('异形管')
    if (reason === '输入法组词中') await input.trigger('compositionstart')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.create).toHaveBeenCalledTimes(reason === '新增失败' ? 1 : 0)
    if (reason.endsWith('失败')) expect(wrapper.text()).toContain(reason)
    expect(line.material_catalog_id).toBe('A')
    expect(line.material_selection?.attributes.material).toBe('铁')
    wrapper.unmount()
  })
})

describe('BOM管材品名属性及规格录入', () => {
  it('只显示当前品名的属性，切换同模板的品名不沿用候选', async () => {
    const { wrapper, line } = await openTubePicker()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('公共铝')
    const search = wrapper.get('[data-field="material"] input[type="search"]')
    expect(search.attributes('placeholder')).toBe('搜索材质')
    await search.setValue('铝')
    await search.trigger('keydown.enter')
    expect(wrapper.get('[data-field="material"]').findAll('.attribute-value')).toHaveLength(0)
    expect(api.addValue).not.toHaveBeenCalled()
    await search.setValue('')
    await choose(wrapper, '铁')
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-value')).toHaveLength(0)
    expect(line.material_selection?.attributes).toEqual({})
    expect(line.unit).toBe('')
    expect(wrapper.text()).toContain('“铁管B”还没有单位“根”，请到原料管理的“可用单位”里加上')
    expect(api.addUnit).not.toHaveBeenCalled()
    expect(api.publicOptions).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('品名还没有固定单位时自动补上，接着就能选；已有单位的不再补', async () => {
    const saved = { ...catalog, id: 'B', name: '铁管B', updated_at: '2026-12-26T00:00:00Z', units: [{ id: 'new-unit', scope: 'BASE', unit_id: 'root', unit_name: '根' }] }
    api.addUnit.mockResolvedValue({ data: saved, etag: 'v2' })
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(api.addUnit).not.toHaveBeenCalled()
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(api.addUnit).toHaveBeenCalledExactlyOnceWith('B', { scope: 'BASE', unit_name: '根' }, 'v1')
    expect(wrapper.emitted('catalog-attribute-added')).toEqual([['B', catalog.updated_at, saved.updated_at]])
    expect(wrapper.find('.selection-error').exists()).toBe(false)
    expect(line).toMatchObject({ material_catalog_id: 'B', unit: '根' })
    expect(line.material_selection).toMatchObject({ unit_id: 'root', catalog_version: saved.updated_at })
    wrapper.unmount()
  })

  it('以前选好但缺单位的一行，打开时补上单位，已选的属性不变', async () => {
    api.detail.mockResolvedValue({ data: { ...catalog, units: [] }, etag: 'v1' })
    api.addUnit.mockResolvedValue({ data: { ...catalog, updated_at: '2026-12-26T00:00:00Z' }, etag: 'v2' })
    const saved = blankLine()
    applyMaterialSelection(saved, catalog, { catalog_version: catalog.updated_at, scope: 'BASE', processing_state: 'RAW', attributes: { material: '铁' } })
    const { wrapper, line } = await openTubePicker(saved, true)
    expect(api.addUnit).toHaveBeenCalledOnce()
    expect(line.unit).toBe('根')
    expect(line.material_selection?.attributes).toEqual({ material: '铁' })
    wrapper.unmount()
  })

  it('正式建单面板可按品名读取候选，无维护权限时只选已有规格', async () => {
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '管材类', catalogOnly: true } })
    await flushPromises()
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.attribute-value').map(item => item.text())).toContain('铁')
    expect(wrapper.text()).not.toContain('公共铝')
    expect(wrapper.find('input[aria-label="新增管材规格"]').exists()).toBe(false)
    expect(api.publicOptions).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('规格栏只有一个输入框，回车按当前形状保存、保留其他属性；已有值直接选择', async () => {
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    const group = wrapper.get('[data-field="section_size"]')
    const input = group.get('input[type="search"]')
    expect(group.findAll('input[type="search"]')).toHaveLength(1)
    await choose(wrapper, '铁')
    await choose(wrapper, '方管')
    await input.setValue('25*25')
    expect(group.find('[role="status"]').exists()).toBe(false)
    await input.trigger('keydown.enter')
    expect(line.tube_diameter).toBe('25*25')
    expect(api.addValue).not.toHaveBeenCalled()
    await input.setValue('32')
    expect(input.attributes('maxlength')).toBe('50')
    expect(group.get('.new-option').text()).toBe('新建『32』')
    await input.trigger('keydown.enter', { isComposing: true })
    expect(api.addValue).not.toHaveBeenCalled()
    api.addValue.mockRejectedValueOnce(new Error('规格保存失败'))
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('规格保存失败')
    expect((input.element as HTMLInputElement).value).toBe('32')
    const saved = { ...catalog, updated_at: '新版本', values: [...catalog.values,
      { id: 'size3', scope: 'BASE', field_key: 'section_size', value: '32', parent_id: 'shape1' }] }
    api.addValue.mockResolvedValueOnce({ data: saved, etag: 'v2' })
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.addValue).toHaveBeenLastCalledWith('A', { scope: 'BASE', field_key: 'section_size', parent_id: 'shape1', value: '32' }, 'v1')
    expect(line.material_selection).toMatchObject({ catalog_version: '新版本', attributes: { shape: '方管', material: '铁', section_size: '32' } })
    expect(wrapper.emitted('catalog-attribute-added')?.at(-1)).toEqual(['A', catalog.updated_at, '新版本'])
    expect(wrapper.emitted('loaded')?.at(-1)).toEqual([saved])
    expect((input.element as HTMLInputElement).value).toBe('32')
    wrapper.unmount()
  })

  it.each([
    ['material', '材质', '钛', 'BASE', 'material', '150'],
    ['color', '颜色', '灰蓝', 'BASE', 'color', '200'],
    ['shape', '形状', '异形', 'BASE', 'shape', '150'],
    ['thickness', '厚度', '1.5', 'BASE', 'thickness', '50'],
    ['spray_color', '喷塑颜色', '哑银', 'SPRAY', 'color', '200'],
  ] as const)('%s搜索无匹配回车只写本品名，保持原弹层、输入焦点和当前结果', async (key, label, value, scope, fieldKey, limit) => {
    const original = mockTubeChoices()
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    await choose(wrapper, '方管')
    await choose(wrapper, '25*25')
    const group = wrapper.get(`[data-field="${key}"]`)
    const input = group.get(`input[aria-label="搜索${label}"]`)
    expect(input.attributes('placeholder')).toBe('搜索或新增' + label)
    expect(wrapper.findAll('.attribute-group input[type="search"]')).toHaveLength(6)
    expect(input.attributes('maxlength')).toBe(limit)
    const node = input.element as HTMLInputElement
    node.focus()
    await input.setValue(value)
    expect(group.findAll('.attribute-value')).toHaveLength(0)
    let finish!: () => void
    api.addValue.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve({ etag: 'tag2', data: { ...original, updated_at: 'v2',
        values: [...original.values, { id: 'opt', scope, field_key: fieldKey, value, parent_id: null }] } })
    }))
    await input.trigger('keydown.enter')
    expect(group.attributes('disabled')).toBeUndefined()
    expect(document.activeElement).toBe(node)
    await input.trigger('keydown.enter')
    expect(api.addValue).toHaveBeenCalledTimes(1)
    expect(api.addValue.mock.calls[0]?.[1]).toMatchObject({ scope, field_key: fieldKey, value })
    finish()
    await flushPromises()
    expect(wrapper.get('.material-name-trigger').attributes('aria-expanded')).toBe('true')
    expect(wrapper.get(`[data-field="${key}"] input[type="search"]`).element).toBe(node)
    expect(document.activeElement).toBe(node)
    expect(node.value).toBe(value)
    expect(group.get('.attribute-value.selected').text()).toBe(value)
    expect(api.detail).toHaveBeenCalledTimes(1)
    expect(api.list).toHaveBeenCalledTimes(1)
    expect(line.material_selection?.catalog_version).toBe('v2')
    expect(line.tube_diameter).toBe(key === 'shape' ? '' : '25*25')
    if (scope === 'SPRAY') expect(line.tube_coating_color).toBe(value)
    else expect(line.material_selection?.attributes[fieldKey]).toBe(value)
    wrapper.unmount()
  })

  it('部分匹配时保留已有候选供点击，回车不替人选，也不把搜索词存成新颜色', async () => {
    mockTubeChoices()
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    const group = wrapper.get('[data-field="spray_color"]')
    const input = group.get('input[type="search"]')
    await input.setValue('喷塑')
    await input.trigger('keydown.enter')
    expect(group.findAll('.attribute-value')).toHaveLength(2)
    expect(line.tube_coating_color).toBe('')
    expect(api.addValue).not.toHaveBeenCalled()
    await choose(wrapper, '喷塑白')
    expect(line.tube_coating_color).toBe('喷塑白')
    await input.setValue('黑')
    expect(group.find('[role="status"]').exists()).toBe(false)
    await input.trigger('keydown.enter')
    expect(line.tube_coating_color).toBe('喷塑白')
    await input.trigger('keydown.down')
    expect(group.get('.is-active').text()).toBe('喷塑黑')
    await input.trigger('keydown.enter')
    expect(line.tube_coating_color).toBe('喷塑黑')
    expect(api.addValue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('回车不再替人做主', () => {
  it('有相近规格时，最下面固定一行新建；上下键选中哪行回车就是哪行', async () => {
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '方管')
    const group = wrapper.get('[data-field="section_size"]')
    const input = group.get('input[type="search"]')
    await input.setValue('25')
    expect(group.findAll('.attribute-value').map(item => item.text())).toEqual(['25*25'])
    expect(group.get('.new-option').text()).toBe('新建『25』')
    await input.trigger('keydown.enter')
    expect(line.tube_diameter).toBe('')
    expect(api.addValue).not.toHaveBeenCalled()
    await input.trigger('keydown.down')
    await input.trigger('keydown.enter')
    expect(line.tube_diameter).toBe('25*25')
    api.addValue.mockResolvedValueOnce({ data: { ...catalog, updated_at: 'v2', values: [...catalog.values,
      { id: 'size25', scope: 'BASE', field_key: 'section_size', value: '25', parent_id: 'shape1' }] }, etag: 'v2' })
    await input.trigger('keydown.down')
    expect(group.get('.is-active').text()).toBe('新建『25』')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.addValue).toHaveBeenCalledWith('A', { scope: 'BASE', field_key: 'section_size', parent_id: 'shape1', value: '25' }, 'v1')
    expect(line.tube_diameter).toBe('25')
    wrapper.unmount()
  })

  it('只差写法的直接用已有的，并说明用了哪个', async () => {
    const notify = vi.spyOn(ElMessage, 'info')
    const { wrapper, line } = await openTubePicker(undefined, true)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '方管')
    const group = wrapper.get('[data-field="section_size"]')
    const input = group.get('input[type="search"]')
    await input.setValue('25×2')
    expect(group.findAll('.attribute-value').map(item => item.text())).toEqual(['25*25'])
    expect(group.get('.new-option').text()).toBe('新建『25*2』')
    await input.setValue('25×25mm')
    expect(group.find('.new-option').exists()).toBe(false)
    await input.trigger('keydown.enter')
    expect(line.tube_diameter).toBe('25*25')
    expect(notify).toHaveBeenCalledWith('已有 25*25，已选用')
    expect(api.addValue).not.toHaveBeenCalled()
    notify.mockRestore()
    wrapper.unmount()
  })

  it('没有维护权限就没有新建这一行', async () => {
    const { wrapper } = await openTubePicker(undefined, false, false)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await wrapper.get('[data-field="material"] input[type="search"]').setValue('钛')
    expect(wrapper.find('.new-option').exists()).toBe(false)
    expect(wrapper.get('[data-field="material"]').text()).toContain('无匹配选项')
    wrapper.unmount()
  })

  it('有相近品名时也能点最下面一行新建', async () => {
    const { wrapper, line } = await openTubePicker(undefined, true, true)
    api.list.mockResolvedValue({ data: [catalog], meta: { total_pages: 1 } })
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('铁管')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.create).not.toHaveBeenCalled()
    api.create.mockResolvedValueOnce({ data: { ...catalog, id: 'new', name: '铁管', values: [] }, etag: 'v1' })
    await wrapper.get('.new-catalog-name .new-option').trigger('click')
    await flushPromises()
    expect(line.part_name).toBe('铁管')
    wrapper.unmount()
  })
})

describe('正式 BOM 各分区的品名选项', () => {
  it.each([
    ['HARDWARE', '五金件', 'flow_unit', 'HARDWARE'], ['PLASTIC', '塑料件类', 'specification', 'PLASTIC'],
    ['AUXILIARY', '辅料类', 'specification', 'AUXILIARY'], ['PACKAGING', '包材类', 'size', 'PACKAGING'],
    ['FABRIC', '面料类', 'width', 'FABRIC'], ['FABRIC_SEMI', '裁剪明细', 'process', 'FABRIC_SEMI'],
    ['FABRIC', '面料类', 'thickness', 'COTTON'], ['FABRIC', '面料类', 'specification', 'AUXILIARY_GENERAL'],
  ] as const)('%s 仅可搜索与追加当前品名的候选', async (category, title, key, template) => {
    const item = { ...catalog, name: '当前品名', category_key: category, template_key: template, values: [
      { id: 'local', scope: 'BASE', field_key: key, value: '候选A', parent_id: null }] }
    api.options.mockResolvedValue({ categories: [{ key: category, templates: [{ key: template, fields: [{ key, label: key, kind: 'text' }] }] }] })
    api.detail.mockResolvedValue({ data: item, etag: 'v1' })
    api.publicOptions.mockRejectedValue(new Error('不应读公共候选'))
    const line = reactive(blankLine())
    if (category === 'FABRIC_SEMI') line.component_kind = 'SEWN_PART'
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: title, presentation: 'dropdown', canEditCatalogAttributes: true,
      componentReference: category === 'FABRIC_SEMI' }, global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    const group = wrapper.get(`[data-field="${key}"]`)
    const search = group.get('input[type="search"]')
    await search.setValue('候选')
    await search.trigger('keydown.enter')
    expect(line.material_selection?.attributes[key]).toBeUndefined()
    await search.setValue('候选a')
    await search.trigger('keydown.enter')
    expect(line.material_selection?.attributes[key]).toBe('候选A')
    expect(group.find('[role="status"]').exists()).toBe(false)
    await search.setValue('新值')
    api.addValue.mockResolvedValueOnce({ data: { ...item, updated_at: 'v2', values: [...item.values,
      { id: 'new', scope: 'BASE', field_key: key, value: '新值', parent_id: null }] }, etag: 'v2' })
    await search.trigger('keydown.enter')
    await flushPromises()
    expect(api.addValue).toHaveBeenCalledWith(item.id, { scope: 'BASE', field_key: key, value: '新值' }, 'v1')
    expect(api.publicOptions).not.toHaveBeenCalled()
    expect(line.material_selection).toMatchObject({ attributes: { [key]: '新值' }, catalog_version: 'v2' })
    expect(group.find('[role="status"]').exists()).toBe(false)
    expect(wrapper.get('.material-name-trigger').attributes('aria-expanded')).toBe('true')
    wrapper.unmount()
  })

  it('新增本次数量单位使用品名单位接口并按返回的真实单位编号选中', async () => {
    const item = { ...catalog, category_key: 'AUXILIARY', template_key: 'AUXILIARY',
      units: [{ id: 'archived', scope: 'BASE', unit_id: 'old-unit', unit_name: '停用单位', selectable: false }] }
    api.options.mockResolvedValue({ categories: [{ key: 'AUXILIARY', templates: [{ key: 'AUXILIARY', fields: [{ key: 'unit', label: '单位', kind: 'unit' }] }] }] })
    api.detail.mockResolvedValue({ data: item, etag: 'v1' })
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '辅料类', presentation: 'dropdown', canEditCatalogAttributes: true }, global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.get('.name-option').trigger('click')
    await flushPromises()
    const input = wrapper.get('[data-field="unit"] input[type="search"]')
    expect(wrapper.get('[data-field="unit"]').text()).not.toContain('停用单位')
    const newUnit = '专用提'
    api.addUnit.mockResolvedValue({ data: { ...item, updated_at: 'v2', units: [{ id: 'local', scope: 'BASE', unit_id: 'real-unit', unit_name: newUnit }] }, etag: 'v2' })
    await input.setValue(newUnit)
    expect(wrapper.get('[data-field="unit"] .new-option').text()).toContain('新建『')
    await input.trigger('keydown.enter')
    await flushPromises()
    expect(api.addUnit).toHaveBeenCalledWith('A', { scope: 'BASE', unit_name: newUnit }, 'v1')
    expect(line.material_selection?.unit_id).toBe('real-unit')
    expect(line.unit).toBe(newUnit)
    expect(wrapper.get('[data-field="unit"] .attribute-value.selected').text()).toBe(newUnit)
    expect(api.addValue).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})

describe('BOM管材换品名保留有效选择', () => {
  it('保留五项有效属性与喷塑色，换用新品名版本且断开旧快照', async () => {
    const current = mockTubeChoices()
    const { wrapper, line } = await openTubePicker()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    for (const value of ['铁', '普通白', '方管', '25*25', '1', '喷塑黑']) await choose(wrapper, value)
    const attributes = { ...line.material_selection!.attributes }
    line.material_selection_snapshot = { ...line.material_selection!, schema_version: 1, catalog_id: 'A',
      category_key: 'TUBE', template_key: 'TUBE', name: '铁管A', unit_id: 'root', unit_name: '根', processing_stage: 'RAW', display_name: '铁管A' }
    const originalSnapshot = line.material_selection_snapshot
    const snapshotBefore = JSON.stringify(originalSnapshot)
    api.detail.mockResolvedValueOnce({ data: { ...current, id: 'B', name: '铁管B', updated_at: 'B新版本', spray_enabled: true } })
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual(attributes)
    expect(line.material_selection?.catalog_version).toBe('B新版本')
    expect(line.material_selection?.scope).toBe('BASE')
    expect(line.material_catalog_id).toBe('B')
    expect(line.part_name).toBe('铁管B')
    expect(line.tube_coating_color).toBe('喷塑黑')
    expect(line.material_selection_snapshot).toBeUndefined()
    expect(JSON.stringify(originalSnapshot)).toBe(snapshotBefore)
    expect(api.publicOptions).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it.each([
    ['方管', '32', { color: '普通白', shape: '方管', thickness: '1' }],
    ['失效形状', '25*25', { color: '普通白', thickness: '1' }],
  ])('新增草稿继承时剔除缺失候选及不属于%s的规格', async (shape, size, expected) => {
    mockTubeChoices()
    const line = reactive(blankLine('根'))
    line.material_selection = { catalog_version: '上一条版本', scope: 'BASE', processing_state: 'RAW',
      attributes: { material: '失效材质', color: '普通白', shape: shape as string, section_size: size as string, thickness: '1', length: '6000' } }
    line.tube_coating_color = '失效喷塑色'
    const { wrapper } = await openTubePicker(line)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual(expected)
    expect(line.material_selection?.catalog_version).toBe(catalog.updated_at)
    expect(line.tube_coating_color).toBe('')
    wrapper.unmount()
  })

  it('新品名未启用半成品时只清喷塑色，不清有效基础颜色', async () => {
    const current = mockTubeChoices()
    const line = reactive(blankLine('根'))
    line.material_selection = { catalog_version: '上一条版本', scope: 'BASE', processing_state: 'RAW', attributes: { color: '普通白' } }
    line.tube_coating_color = '喷塑黑'
    api.detail.mockResolvedValueOnce({ data: { ...current, spray_enabled: false } })
    const { wrapper } = await openTubePicker(line)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual({ color: '普通白' })
    expect(line.tube_coating_color).toBe('')
    wrapper.unmount()
  })

  it('首次空白选名不自动选择任何属性或喷塑色', async () => {
    mockTubeChoices()
    const { wrapper, line } = await openTubePicker()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual({})
    expect(line.tube_coating_color).toBe('')
    expect(wrapper.findAll('.attribute-value.selected')).toHaveLength(0)
    wrapper.unmount()
  })

  it('无selection的旧管材字段只继承当前品名中有效值', async () => {
    mockTubeChoices()
    const line = reactive(blankLine('根'))
    Object.assign(line, { material: '铁', tube_shape: '方管', tube_diameter: '25*25', tube_thickness: '1' })
    const { wrapper } = await openTubePicker(line)
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(line.material_selection?.attributes).toEqual({ material: '铁', shape: '方管', section_size: '25*25', thickness: '1' })
    wrapper.unmount()
  })
})

describe('公共候选仅在当前选择器会话复用', () => {
  it('同模板品名复用BASE和SPRAY，详情仍重新读取；重开组件不沿用缓存', async () => {
    mockSprayCatalog('TUBE')
    const { wrapper, line } = await start()
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    api.detail.mockResolvedValueOnce({ data: { ...catalog, id: 'B', name: '铁管B', spray_enabled: false, updated_at: 'B新版本' } })
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(api.detail).toHaveBeenCalledTimes(2)
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    expect(line.material_selection?.catalog_version).toBe('B新版本')
    expect(wrapper.emitted('loaded')?.at(-1)?.[0]).toMatchObject({ id: 'B', spray_enabled: false })
    await choose(wrapper, '普通白')
    expect(api.detail).toHaveBeenCalledTimes(2)
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    const reopened = await start()
    expect(api.publicOptions).toHaveBeenCalledTimes(4)
    reopened.wrapper.unmount()
  })

  it('维护关闭清除两种scope的缓存，更新候选并保留已选草稿', async () => {
    mockSprayCatalog('TUBE')
    const { wrapper, line } = await start()
    await choose(wrapper, '普通白')
    line.tube_coating_color = '喷塑黑'
    const before = JSON.stringify(line.material_selection)
    api.publicOptions.mockImplementation(async ({ scope }: { scope: 'BASE' | 'SPRAY' }) => ({
      category_key: 'TUBE', template_key: 'TUBE', scope, fields: [], units: [],
      values: [{ id: scope, scope, field_key: 'color', value: scope === 'BASE' ? '新增蓝' : '新增喷塑蓝', parent_id: null }],
    }))
    await wrapper.setProps({ refreshKey: 1 })
    await flushPromises()
    expect(api.publicOptions).toHaveBeenCalledTimes(4)
    expect(api.detail).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('新增蓝')
    expect(wrapper.emitted('public-options')?.at(-1)?.[0]).toMatchObject({ values: [{ value: '新增喷塑蓝' }] })
    expect(JSON.stringify(line.material_selection)).toBe(before)
    expect(line.tube_coating_color).toBe('喷塑黑')
    wrapper.unmount()
  })

  it('不同category或template不会复用另一上下文的公共候选', async () => {
    const { wrapper } = await start()
    api.detail.mockResolvedValueOnce({ data: { ...catalog, id: 'B', category_key: 'HARDWARE', template_key: 'HARDWARE' } })
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), category_key: 'HARDWARE', template_key: 'HARDWARE' })
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    expect(api.publicOptions).toHaveBeenLastCalledWith({ category_key: 'HARDWARE', template_key: 'HARDWARE', scope: 'BASE' })
    wrapper.unmount()
  })

  it('响应上下文不匹配时拒绝并且不缓存，后续选择重新请求', async () => {
    api.publicOptions.mockResolvedValueOnce({ ...publicOptions(), scope: 'SPRAY' })
    const { wrapper, line } = await start()
    expect(wrapper.get('[role="alert"]').text()).toContain('公共属性与当前品名模板不一致')
    expect(line.material_catalog_id).toBeFalsy()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    expect(line.material_catalog_id).toBe('A')
    wrapper.unmount()
  })

  it('维护刷新前迟到的公共候选不能覆盖新选择或写回缓存', async () => {
    let finishOld!: (value: unknown) => void
    api.publicOptions.mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '管材类' } })
    await flushPromises()
    const vm = wrapper.vm as unknown as { pickName: (id: string) => Promise<void> }
    const oldRequest = vm.pickName('A')
    await flushPromises()
    await wrapper.setProps({ refreshKey: 1 })
    await flushPromises()
    await vm.pickName('B')
    finishOld({ ...publicOptions(), values: [{ id: 'old', scope: 'BASE', field_key: 'material', value: '迟到旧候选', parent_id: null }] })
    await oldRequest
    await vm.pickName('A')
    await flushPromises()
    expect(api.publicOptions).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('公共铝')
    expect(wrapper.text()).not.toContain('迟到旧候选')
    wrapper.unmount()
  })
})

describe('BOM包材精简选择属性', () => {
  it.each([
    ['CARTON', ['material', 'layers', 'size', 'box_type', 'model', 'color', 'printing', 'unit']],
    ['BAG', ['material', 'color', 'size', 'box_type', 'model', 'thickness', 'bag_type', 'printing', 'unit']],
    ['PACKAGING_GENERAL', ['material', 'color', 'specification', 'box_type', 'model', 'unit']],
  ] as const)('%s使用纸质与单位，新选择剔除已停用字段', async (templateKey, keys) => {
    const labels: Record<string, string> = { material: '纸质/材质', box_type: '箱子形状', model: '型号', layers: '层数', printing: '印刷版本/唛头', unit: '可用单位' }
    api.options.mockResolvedValue({ categories: [{ key: 'PACKAGING', templates: [{ key: templateKey,
      fields: keys.map(key => ({ key, label: labels[key] || key, kind: key === 'unit' ? 'unit' : 'text' })),
    }] }] })
    api.detail.mockResolvedValue({ data: { ...catalog, category_key: 'PACKAGING', template_key: templateKey,
      values: [{ id: 'local', scope: 'BASE', field_key: 'material', value: '新纸质', parent_id: null }] }, etag: 'v1' })
    api.publicOptions.mockResolvedValue({ category_key: 'PACKAGING', template_key: templateKey, scope: 'BASE',
      fields: [], values: [{ id: 'material', field_key: 'material', value: '新纸质' }], units: [] })
    const hidden = Object.fromEntries(keys.filter(key => ['layers', 'box_type', 'printing', 'model'].includes(key)).map(key => [key, '历史原文']))
    const line = reactive({ ...blankLine(), material_catalog_id: 'A', material_selection: {
      catalog_version: catalog.updated_at, scope: 'BASE' as const, processing_state: 'RAW' as const, attributes: { ...hidden },
    } })
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '包材类', presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    const shown = wrapper.findAll('legend').map(field => field.text())
    expect(shown).toEqual(expect.arrayContaining(['纸质/材质', '本次数量单位']))
    expect(shown.some(label => /层数|箱子形状|印刷|型号/.test(label))).toBe(false)
    await choose(wrapper, '新纸质')
    expect(line.material_selection.attributes).toEqual({ ...(hidden.layers && { layers: hidden.layers }), material: '新纸质' })
    wrapper.unmount()
  })
})

it('网布使用面料分类的门幅，即使另一分类有同键的通用模板', async () => {
  const template = 'AUXILIARY_GENERAL'
  const width = { key: 'width', label: '门幅', kind: 'text' }
  api.options.mockResolvedValue({ categories: [
    { key: 'AUXILIARY', templates: [{ key: template, fields: [] }] },
    { key: 'FABRIC', templates: [{ key: template, fields: [width] }] },
  ] })
  api.detail.mockResolvedValue({ data: { ...catalog, category_key: 'FABRIC', template_key: template,
    values: [{ id: 'mesh-width', scope: 'BASE', field_key: 'width', value: '1.42' }] } })
  const line = reactive({ ...blankLine(), material_catalog_id: catalog.id, material_selection: {
    catalog_version: catalog.updated_at, scope: 'BASE' as const, processing_state: 'RAW' as const, attributes: {},
  } })
  const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle: '面料类', presentation: 'dropdown' },
    global: { stubs: { ElPopover: PopoverStub } } })
  await flushPromises()
  await wrapper.get('.material-name-trigger').trigger('click')
  expect(wrapper.findAll('legend').map(field => field.text())).toContain('门幅')
  await choose(wrapper, '1.42')
  expect(line.fabric_width).toBe('1.42')
  expect(line.specification).toBe('')
  wrapper.unmount()
})

describe('BOM弹层独立喷塑颜色', () => {
  it.each([
    ['PLASTIC', '塑料件类', ['material', 'color', 'model', 'size', 'tube_size', 'specification', 'unit'], ['材质', '颜色', '规格', '适配管材尺寸', '本次数量单位'], 'model'],
    ['FABRIC', '面料类', ['material', 'color', 'fabric_spec', 'width', 'gram_weight', 'finish', 'unit'], ['材质', '颜色', '面料规格', '门幅', '单位'], 'finish'],
  ] as const)('%s精简可选字段，改选时不删除已保存的隐藏属性', async (categoryKey, sectionTitle, keys, labels, hiddenKey) => {
    const fieldLabels: Record<string, string> = { material: '材质', color: '颜色', specification: '规格描述', tube_size: '适配管材尺寸', fabric_spec: '面料规格', width: '门幅', unit: '可用单位' }
    api.options.mockResolvedValue({ categories: [{ key: categoryKey, templates: [{ key: categoryKey,
      fields: keys.map(key => ({ key, label: fieldLabels[key] || key, kind: 'text' })),
    }] }] })
    api.detail.mockResolvedValue({ data: { ...catalog, category_key: categoryKey, template_key: categoryKey,
      values: [{ id: 'local', scope: 'BASE', field_key: 'material', value: '新材质', parent_id: null }] }, etag: 'v1' })
    api.publicOptions.mockResolvedValue({ category_key: categoryKey, template_key: categoryKey, scope: 'BASE',
      fields: [], values: [{ id: 'material', field_key: 'material', value: '新材质' }], units: [] })
    const line = reactive({ ...blankLine(), material_catalog_id: 'A', material_selection: {
      catalog_version: catalog.updated_at, scope: 'BASE' as const, processing_state: 'RAW' as const, attributes: { [hiddenKey]: '历史隐藏值' },
    } })
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle, presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    expect(wrapper.findAll('legend').map(field => field.text())).toEqual(labels)
    await choose(wrapper, '新材质')
    expect(line.material_selection.attributes).toMatchObject({ material: '新材质', [hiddenKey]: '历史隐藏值' })
    wrapper.unmount()
  })

  it.each([
    ['TUBE', '管材类', 'tube_coating_color'],
    ['HARDWARE', '五金件', 'powder_coating_color'],
  ] as const)('%s 喷塑颜色与普通颜色分离，并和外部表单共享已选值', async (categoryKey, sectionTitle, colorField) => {
    mockSprayCatalog(categoryKey)
    const line = reactive(blankLine())
    line[colorField] = '原品名喷塑色'
    const wrapper = mount(MaterialSelectionPanel, {
      props: { line, sectionTitle, presentation: 'dropdown', refreshKey: 0 },
      global: { stubs: { ElPopover: PopoverStub } },
    })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(line[colorField]).toBe('')
    expect(wrapper.get('.spray-color-group').find('.selected').exists()).toBe(false)
    await choose(wrapper, '普通白')
    await choose(wrapper, '喷塑黑')
    expect(line[colorField]).toBe('喷塑黑')
    expect(line.material_selection?.attributes).toEqual({ color: '普通白' })
    line[colorField] = '喷塑白'
    await flushPromises()
    expect(wrapper.get('.spray-color-group .selected').text()).toBe('喷塑白')
    await wrapper.setProps({ refreshKey: 1 })
    await flushPromises()
    expect(line[colorField]).toBe('喷塑白')
    expect(wrapper.get('.spray-color-group .selected').text()).toBe('喷塑白')
    expect(wrapper.emitted('public-options')?.at(-1)?.[0]).toMatchObject({ scope: 'SPRAY' })
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(line[colorField]).toBe(categoryKey === 'TUBE' ? '喷塑白' : '')
    wrapper.unmount()
  })

  it('五金下拉只保留五项基础属性及已启用的喷塑颜色', async () => {
    mockSprayCatalog('HARDWARE')
    api.options.mockResolvedValue({ categories: [{ key: 'HARDWARE', templates: [{ key: 'HARDWARE', supports_spray: true,
      fields: ['material', 'color', 'surface_finish', 'specification', 'size', 'thread', 'flow_unit', 'unit'].map(key => ({ key, label: key, kind: 'text' })),
    }] }] })
    const wrapper = mount(MaterialSelectionPanel, {
      props: { line: reactive(blankLine()), sectionTitle: '五金件', presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } },
    })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.attribute-groups').classes()).not.toContain('attribute-groups--four-columns')
    expect(wrapper.get('.attribute-groups').attributes('style')).toContain('--material-attribute-rows: 2')
    expect(wrapper.findAll('legend').map(field => field.text())).toEqual(['material', 'color', '型号规格', 'flow_unit', '本次数量单位', '喷塑颜色'])
    wrapper.unmount()
  })

  it.each([['TUBE', '管材类', 'tube_coating_color'], ['HARDWARE', '五金件', 'powder_coating_color']] as const)('%s未启用半成品时隐藏喷塑组且保留载入的历史颜色', async (categoryKey, sectionTitle, colorField) => {
    mockSprayCatalog(categoryKey, false)
    const line = reactive(blankLine())
    line.material_catalog_id = 'A'
    line[colorField] = '旧喷塑色'
    const wrapper = mount(MaterialSelectionPanel, {
      props: { line, sectionTitle, presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } },
    })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    expect(wrapper.find('.spray-color-group').exists()).toBe(false)
    const vm = wrapper.vm as unknown as { chooseSprayColor: (value: string) => void }
    vm.chooseSprayColor('喷塑黑')
    expect(line[colorField]).toBe('旧喷塑色')
    expect(line.material_selection?.attributes.color).toBeUndefined()
    wrapper.unmount()
  })

  it('品名分页使用独立箭头，搜索原文交给后端匹配', async () => {
    api.list.mockResolvedValue({ data: [catalog], meta: { total_pages: 2 } })
    const { wrapper } = await start()
    expect(wrapper.get('.catalog-pages').text()).toBe('1/2')
    expect(wrapper.get('.catalog-name-list').find('.catalog-pages').exists()).toBe(false)
    expect(wrapper.get('[aria-label="上一页"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[aria-label="下一页"]').trigger('click')
    await flushPromises()
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }))
    await wrapper.get('[aria-label="筛选品名"]').setValue('uxzcg')
    await wrapper.get('.catalog-names form').trigger('submit')
    await flushPromises()
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'uxzcg', page: 1 }))
    wrapper.unmount()
  })
})

describe('BOM品名自动搜索', () => {
  afterEach(() => vi.useRealTimers())

  it('输入停止后自动查找，连续输入合并请求、回到第一页，清空恢复全部候选', async () => {
    api.list.mockResolvedValue({ data: [catalog], meta: { total_pages: 3 } })
    const { wrapper } = await openTubePicker()
    await wrapper.get('[aria-label="下一页"]').trigger('click')
    await flushPromises()
    api.list.mockClear()
    vi.useFakeTimers()
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('铁')
    await vi.advanceTimersByTimeAsync(180)
    await input.setValue('铁管')
    await vi.advanceTimersByTimeAsync(249)
    expect(api.list).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(51)
    expect(api.list).toHaveBeenCalledTimes(1)
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: '铁管', page: 1 }))
    await input.setValue('')
    await vi.advanceTimersByTimeAsync(300)
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: '', page: 1 }))
    wrapper.unmount()
  })

  it('中文组词不查找，组词结束自动查询；回车立即查询且取消待发计时器', async () => {
    const { wrapper } = await openTubePicker()
    api.list.mockClear()
    vi.useFakeTimers()
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.trigger('compositionstart')
    ;(input.element as HTMLInputElement).value = '铁管'
    await input.trigger('input')
    await vi.advanceTimersByTimeAsync(600)
    expect(api.list).not.toHaveBeenCalled()
    await input.trigger('compositionend')
    await vi.advanceTimersByTimeAsync(300)
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: '铁管' }))
    api.list.mockClear()
    await input.setValue('圆管')
    await wrapper.get('.catalog-names form').trigger('submit')
    await flushPromises()
    expect(api.list).toHaveBeenCalledTimes(1)
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: '圆管' }))
    await vi.advanceTimersByTimeAsync(300)
    expect(api.list).toHaveBeenCalledTimes(1)
    await input.setValue('卸载前输入')
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(300)
    expect(api.list).toHaveBeenCalledTimes(1)
  })

  it('新输入立即使旧响应失效，未匹配和未配置使用不同提示', async () => {
    const { wrapper } = await openTubePicker()
    let finishOld!: (value: unknown) => void
    api.list.mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    vi.useFakeTimers()
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('旧')
    await wrapper.get('.catalog-names form').trigger('submit')
    await input.setValue('新')
    finishOld({ data: [{ ...catalog, name: '迟到的旧结果' }], meta: { total_pages: 9 } })
    await flushPromises()
    expect(wrapper.text()).not.toContain('迟到的旧结果')
    api.list.mockResolvedValueOnce({ data: [{ ...catalog, name: '新结果' }], meta: { total_pages: 1 } })
    await vi.advanceTimersByTimeAsync(300)
    expect(wrapper.get('.name-option').text()).toBe('新结果')
    await input.setValue('无结果')
    api.list.mockResolvedValueOnce({ data: [], meta: { total_pages: 1 } })
    await vi.advanceTimersByTimeAsync(300)
    expect(wrapper.text()).toContain('无匹配品名')
    expect(wrapper.text()).not.toContain('暂无品名，请到')
    wrapper.unmount()
  })

  it('后发搜索完成后才返回的旧响应不能覆盖列表或错误状态', async () => {
    const { wrapper } = await openTubePicker()
    let finishOld!: (value: unknown) => void
    api.list.mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    vi.useFakeTimers()
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('旧')
    await vi.advanceTimersByTimeAsync(300)
    api.list.mockResolvedValueOnce({ data: [{ ...catalog, name: '新结果' }], meta: { total_pages: 1 } })
    await input.setValue('新')
    await vi.advanceTimersByTimeAsync(300)
    expect(wrapper.get('.name-option').text()).toBe('新结果')
    finishOld({ data: [{ ...catalog, name: '迟到旧结果' }], meta: { total_pages: 8 } })
    await flushPromises()
    expect(wrapper.get('.name-option').text()).toBe('新结果')
    expect(wrapper.find('.catalog-pages').exists()).toBe(false)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('搜索失败后能重试且不锁死已选属性，成功搜索不能清除详情读取错误', async () => {
    mockTubeChoices()
    const { wrapper, line } = await openTubePicker()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    api.list.mockRejectedValueOnce(new Error('品名搜索失败'))
    vi.useFakeTimers()
    const input = wrapper.get('[aria-label="筛选品名"]')
    await input.setValue('铁')
    await vi.advanceTimersByTimeAsync(300)
    expect(wrapper.get('[role="alert"]').text()).toContain('品名搜索失败')
    await choose(wrapper, '普通白')
    expect(line.material_selection?.attributes.color).toBe('普通白')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    api.detail.mockRejectedValueOnce(new Error('品名详情读取失败'))
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    await input.setValue('管')
    await vi.advanceTimersByTimeAsync(300)
    expect(wrapper.get('[role="alert"]').text()).toContain('品名详情读取失败')
    expect(line.material_selection?.attributes.color).toBe('普通白')
    wrapper.unmount()
  })

  it.each(['catalog', 'sample'] as const)('%s普通面板仍使用原回车查询方式', async source => {
    sampleApi.options.mockImplementation(api.options.getMockImplementation()!)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '管材类', source } })
    await flushPromises()
    const list = source === 'sample' ? sampleApi.list : api.list
    list.mockClear()
    vi.useFakeTimers()
    await wrapper.get('[aria-label="筛选品名"]').setValue('铁管')
    await vi.advanceTimersByTimeAsync(500)
    expect(list).not.toHaveBeenCalled()
    await wrapper.get('.catalog-names form').trigger('submit')
    await flushPromises()
    expect(list).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})

describe('BOM属性输入筛选', () => {
  it.each(['catalog', 'sample'] as const)('%s普通包材面板只展示可选字段', async source => {
    const definitions = { categories: [{ key: 'PACKAGING', templates: [{ key: 'CARTON', fields: [
      { key: 'model', label: '型号', kind: 'text' }, { key: 'color', label: '颜色', kind: 'text' },
    ] }] }] }
    const detail = { data: { ...catalog, category_key: 'PACKAGING', template_key: 'CARTON' } }
    const options = { category_key: 'PACKAGING', template_key: 'CARTON', scope: 'BASE', fields: [], units: [], values: [
      { id: 'model', field_key: 'model', value: '旧型号' }, { id: 'color', field_key: 'color', value: '白' },
    ] }
    api.options.mockResolvedValue(definitions)
    api.detail.mockResolvedValue(detail)
    api.publicOptions.mockResolvedValue(options)
    sampleApi.options.mockResolvedValue(definitions)
    sampleApi.detail.mockResolvedValue(detail)
    sampleApi.publicOptions.mockResolvedValue(options)
    sampleApi.list.mockImplementation(api.list.getMockImplementation()!)
    const wrapper = mount(MaterialSelectionPanel, { props: { line: reactive(blankLine()), sectionTitle: '包材类', source } })
    await flushPromises()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('legend').map(item => item.text())).toEqual(['颜色'])
    expect(wrapper.find('input[type="search"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it.each([
    ['HARDWARE', '五金件', 'HARDWARE', ['color', 'specification']],
    ['PLASTIC', '塑料件类', 'PLASTIC', ['color', 'specification']],
    ['AUXILIARY', '辅料类', 'AUXILIARY', ['color', 'specification', 'material']],
    ['PACKAGING', '包材类', 'CARTON', ['color', 'size']],
    ['PACKAGING', '包材类', 'BAG', ['color', 'size']],
    ['PACKAGING', '包材类', 'PACKAGING_GENERAL', ['color', 'specification']],
  ] as const)('%s / %s / %s各指定属性独立匹配且不写入搜索文本', async (categoryKey, sectionTitle, templateKey, keys) => {
    api.options.mockResolvedValue({ categories: [{ key: categoryKey, templates: [{ key: templateKey,
      fields: keys.map(key => ({ key, label: key, kind: 'text' })),
    }] }] })
    api.detail.mockImplementation(async (id: string) => ({ data: { ...catalog, id, category_key: categoryKey, template_key: templateKey,
      values: keys.flatMap(key => ['ABC-10', '其他20'].map(value => ({ id: `${key}-${value}`, scope: 'BASE', field_key: key, value, parent_id: null }))) } }))
    api.publicOptions.mockResolvedValue({ category_key: categoryKey, template_key: templateKey, scope: 'BASE', fields: [], units: [],
      values: keys.flatMap(key => ['ABC-10', '其他20'].map(value => ({ id: `${key}-${value}`, field_key: key, value }))),
    })
    const line = reactive(blankLine())
    const wrapper = mount(MaterialSelectionPanel, { props: { line, sectionTitle, presentation: 'dropdown' },
      global: { stubs: { ElPopover: PopoverStub } } })
    await flushPromises()
    await wrapper.get('.material-name-trigger').trigger('click')
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    const groups = wrapper.findAll('.attribute-group')
    for (const group of groups) {
      await group.findAll('.attribute-value')[0]!.get('input[type="radio"]').setValue(true)
      const selection = JSON.stringify(line.material_selection)
      await group.get('input[type="search"]').setValue('abc10')
      expect(group.findAll('.attribute-value').map(item => item.text())).toEqual(['ABC-10'])
      await group.get('input[type="search"]').setValue('不存在')
      expect(group.findAll('.attribute-value')).toHaveLength(0)
      expect(group.text()).toContain('无匹配选项')
      expect(group.text()).not.toContain('暂无已有选项')
      expect(JSON.stringify(line.material_selection)).toBe(selection)
      await group.get('input[type="search"]').setValue('')
      expect(group.get('.attribute-value.selected').text()).toBe('ABC-10')
    }
    await groups[0]!.get('input[type="search"]').setValue('不存在')
    await wrapper.findAll('.name-option')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('input[type="search"]').every(input => !(input.element as HTMLInputElement).value)).toBe(true)
    wrapper.unmount()
  })

  it('管材普通颜色与喷塑颜色独立搜索，过滤期间保留两种已选颜色', async () => {
    mockSprayCatalog('TUBE')
    const { wrapper, line } = await openTubePicker()
    await wrapper.findAll('.name-option')[0]!.trigger('click')
    await flushPromises()
    await choose(wrapper, '普通白')
    await choose(wrapper, '喷塑黑')
    const colors = wrapper.get('.attribute-group[data-field="color"]')
    // 管材的本色很少选，排在最后
    expect(wrapper.findAll('.attribute-group').at(-1)!.attributes('data-field')).toBe('color')
    const spray = wrapper.get('.spray-color-group')
    await colors.get('input[type="search"]').setValue('不存在')
    expect(colors.findAll('.attribute-value')).toHaveLength(0)
    expect(spray.findAll('.attribute-value')).toHaveLength(2)
    await spray.get('input[type="search"]').setValue('白')
    expect(spray.findAll('.attribute-value').map(item => item.text())).toEqual(['喷塑白'])
    expect(line.material_selection?.attributes.color).toBe('普通白')
    expect(line.tube_coating_color).toBe('喷塑黑')
    await colors.get('input[type="search"]').setValue('')
    await spray.get('input[type="search"]').setValue('')
    expect(colors.get('.attribute-value.selected').text()).toBe('普通白')
    expect(spray.get('.attribute-value.selected').text()).toBe('喷塑黑')
    wrapper.unmount()
  })
})
