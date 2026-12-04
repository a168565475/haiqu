import ElementPlus, { ElOption, ElSelect } from 'element-plus'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import * as api from '@/api/purchaseGroups'
import { addMaterialAttributeValue } from '@/api/materialCatalog'
import type { PackagingPurchaseSource, PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup'
import { pageInstanceKey } from '@/utils/pageInstanceKey'
import PackagingPurchaseFormView from './PackagingPurchaseFormView.vue'

vi.mock('@/api/purchaseGroups', () => ({
  fetchPackagingPurchaseOptions: vi.fn(), fetchPackagingPurchaseSources: vi.fn(),
  preparePackagingPurchase: vi.fn(), preparePackagingPurchasePage: vi.fn(),
  fetchPackagingPurchasePage: vi.fn(), writePackagingPurchasePage: vi.fn(), writePackagingRequirement: vi.fn(),
  fetchPackagingMaterials: vi.fn(), fetchPackagingMaterial: vi.fn(), fetchPackagingMaterialOptions: vi.fn(),
}))
vi.mock('@/api/materialCatalog', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/materialCatalog')>(), addMaterialAttributeValue: vi.fn(),
}))
let canEditCatalog = false
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  user: { is_superuser: false },
  hasPermission: (code: string) => code === 'procurement.manage_packagingpurchase' || (canEditCatalog && code === 'material_catalog.change_materialcatalog'),
}) }))

const session = '7956a29d-8392-45d0-ab6d-d5742c5953df'
const sources: PackagingPurchaseSource[] = [
  ['one', 'a'], ['one', 'b'], ['two', 'c'],
].map(([task, bom]) => ({
  production_task_id: task!, task_number: 'HT-' + task, bom_id: 'bom-' + bom,
  bom_number: 'BOM-' + bom, product_name: '测试折叠椅', source_revision: 'revision-' + bom,
}))
const suppliers = [{ id: 'box-vendor', supplier_number: 'GYS00001', supplier_name: '纸箱供应商', supplier_categories: ['PACKAGING'] as const }]

function group(task: string, saved = false): PurchaseGroup {
  const groupSource = {
    product_line_id_snapshot: 'product-' + task, source_bom_id_snapshot: 'bom-' + task,
  }
  const quantitySource = { source_bom_line_id_snapshot: 'bom-line-' + task, required_quantity: '20', source_unit_text: '个' }
  const source: PurchaseGroupProgressLine = {
    ...quantitySource, id: 'line-' + task, line_number: 1, product_line_id_snapshot: groupSource.product_line_id_snapshot,
    remaining_purchase_quantity: saved ? '0' : '20',
    purchased_quantity: '0', accepted_quantity: '0', progress_percent: '0', is_satisfied: false,
    compatibility_issues: [],
    source_snapshot: {
      ...quantitySource, bom_id: groupSource.source_bom_id_snapshot, bom_line_id: quantitySource.source_bom_line_id_snapshot,
      product_line_id_snapshot: groupSource.product_line_id_snapshot,
      product_name_snapshot: '测试折叠椅', bom_number_snapshot: 'BOM-' + task,
      product_number_snapshot: '', product_code_snapshot: '', product_specification_snapshot: '',
      section_type_snapshot: 'PACKAGING', section_title_snapshot: '包材类', category_snapshot: '包材',
      source_quantity_field: '', source_quantity_text: '20', quantity_parse_status: 'READY', calculation_snapshot: {},
      part_name_snapshot: '纸箱-' + task, material_snapshot: '纸箱', raw_material_snapshot: '',
      specification_snapshot: '20×30', material_attributes_snapshot: {
        fields: [
          { key: 'material', label: '材质', value: '瓦楞纸' },
          { key: 'size', label: '尺寸', value: '20×30' },
          { key: 'color', label: '颜色', value: '白色' },
          { key: 'printing', label: '印刷版本', value: '客户版 A' },
        ],
      },
    },
  }
  return {
    ...groupSource, id: 'group-' + task, group_number: 'CGZD-' + task,
    production_task_id: task, production_task_number_snapshot: 'HT-' + task,
    sales_order_number_snapshot: '', customer_name_snapshot: '', source_revision: 'revision-' + task,
    compatibility_issues: [], created_at: '2026-11-24T01:00:00Z', updated_at: '2026-11-24T01:00:00Z',
    progress: { status: 'PENDING', lines: [source], external_supply_line_ids: [], line_count: 1, satisfied_line_count: 0 },
    batch_page: {
      current_batch_number: saved ? 1 : null, next_batch_number: 2, submitted_line_ids: saved ? [source.id] : [],
      draft_orders: saved ? [{ id: 'draft-1', order_number: 'CGDD-1', suppliers: ['纸箱供应商'], line_count: 1, total_amount: '40' }] : [],
    },
    products: [{ product_line_id: groupSource.product_line_id_snapshot, product_name: '测试折叠椅',
      specification: '折叠', material: '', color_card: '', color_name: '红色', color_code: '', order_quantity: '1000', order_unit: '套' }],
    batches: saved ? [{ id: 'draft-1', batch_session_id: session, batch_number: 1, batch_type: 'SUPPLEMENT', status: 'DRAFT',
      order_number: 'CGDD-1', currency_code_snapshot: 'CNY', total_amount: '40' }] : [],
  }
}

let wrapper: VueWrapper | undefined
beforeAll(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }))
afterAll(() => vi.unstubAllGlobals())
afterEach(() => { wrapper?.unmount(); wrapper = undefined })

beforeEach(() => {
  vi.resetAllMocks()
  canEditCatalog = false
  vi.mocked(api.fetchPackagingPurchaseSources).mockResolvedValue(sources)
  vi.mocked(api.fetchPackagingPurchaseOptions).mockResolvedValue({
    suppliers: suppliers.map(supplier => ({ ...supplier, supplier_categories: [...supplier.supplier_categories] })),
    currencies: [{ id: 'cny', code: 'CNY', name: '人民币', symbol: '¥' }],
    default_currency_id: 'cny', production_tasks: [],
  })
  vi.mocked(api.preparePackagingPurchase).mockImplementation(async selected =>
    [...new Set(selected.map(source => source.production_task_id))].map(task => group(task)))
  vi.mocked(api.preparePackagingPurchasePage).mockImplementation(async (selected, kept) => ({
    groups: [...new Set([...kept.map(id => id.slice('group-'.length)), ...selected.map(source => source.production_task_id)])].map(task => group(task)),
    etag: '"page-etag"',
  }))
  vi.mocked(api.fetchPackagingPurchasePage).mockImplementation(async ids =>
    ({ groups: ids.map(id => group(id.slice('group-'.length))), etag: '"page-etag"' }))
})

async function open(path = '/packaging-purchases/new') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { name: 'packaging-purchase-create', path: '/packaging-purchases/new', component: PackagingPurchaseFormView },
      { name: 'packaging-purchase-batch', path: '/packaging-purchases/batch', component: PackagingPurchaseFormView },
      { name: 'packaging-purchases', path: '/packaging-purchases', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  wrapper = mount({
    setup: () => () => h(RouterView, { key: pageInstanceKey(router.currentRoute.value, 'buyer') }),
  }, { global: { plugins: [router, ElementPlus], stubs: { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' } } } })
  await flushPromises()
  return { router, page: wrapper }
}

async function choose(page: VueWrapper, tasks: string[]) {
  page.getComponent(ElSelect).vm.$emit('change', tasks)
  await flushPromises()
}

it('新建包材只列有未建产品的任务，同任务只带入尚未建过的产品', async () => {
  const mixed = sources.map((source, index) => ({
    ...source, existing_purchase_group_id: index === 1 ? null : 'group-' + source.production_task_id,
  }))
  vi.mocked(api.fetchPackagingPurchaseSources).mockResolvedValue(mixed)
  const { page } = await open()
  const taskSelect = page.getComponent(ElSelect)
  expect(taskSelect.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['one'])
  await choose(page, ['one'])
  expect(api.preparePackagingPurchasePage).toHaveBeenCalledWith([mixed[1]], [], expect.any(String))
  expect(taskSelect.props('modelValue')).toEqual(['one'])
})

it('从任务通知可以打开原包材需求', async () => {
  const existing = sources.map(source => ({ ...source, existing_purchase_group_id: 'group-' + source.production_task_id }))
  vi.mocked(api.fetchPackagingPurchaseSources).mockResolvedValue(existing)
  const { page } = await open('/packaging-purchases/new?production_task_id=one')
  expect(api.fetchPackagingPurchasePage).toHaveBeenCalledWith(['group-one'], expect.any(String))
  expect(page.getComponent(ElSelect).props('modelValue')).toEqual(['one'])
  expect(page.get('[data-testid="packaging-material-table"]').text()).toContain('纸箱-one')
})

it('同页准备失败仍可选，成功后取消勾选不再列入候选，保留的需求可续填', async () => {
  const third = { ...sources[2]!, production_task_id: 'three', task_number: 'HT-three', bom_id: 'bom-d' }
  vi.mocked(api.fetchPackagingPurchaseSources).mockResolvedValue([...sources, third])
  vi.mocked(api.preparePackagingPurchasePage).mockRejectedValueOnce(new Error('prepare failed'))
  const { page } = await open()
  const options = () => page.getComponent(ElSelect).findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))
  await choose(page, ['one'])
  expect(options()).toContain('one')
  await choose(page, ['one', 'two'])
  expect(page.getComponent(ElSelect).props('modelValue')).toEqual(['one', 'two'])
  await choose(page, ['two'])
  expect(options().sort()).toEqual(['three', 'two'])
  expect(api.fetchPackagingPurchasePage).toHaveBeenLastCalledWith(['group-two'], expect.any(String))
  expect(page.get('[data-testid="packaging-material-table"]').text()).toContain('纸箱-two')
  await choose(page, ['two', 'three'])
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith([third], ['group-two'], expect.any(String))
})

it('多选任务后仍然只有一张可填表，同任务两份 BOM 一起加载', async () => {
  const { page, router } = await open()
  expect(page.get('h1').text()).toBe('填写包材采购')
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1)
  expect(page.text()).toContain('选择生产任务单后即可填写包材')
  expect(api.preparePackagingPurchasePage).not.toHaveBeenCalled()

  let resolveFirstPage!: (page: { groups: PurchaseGroup[]; etag: string }) => void
  vi.mocked(api.preparePackagingPurchasePage).mockReturnValueOnce(new Promise(resolve => { resolveFirstPage = resolve }))
  await choose(page, ['one'])
  expect(page.getComponent(ElSelect).props('modelValue')).toEqual(['one'])
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith(sources.slice(0, 2), [], expect.any(String))
  resolveFirstPage({ groups: [group('one')], etag: '"first-etag"' })
  await flushPromises()
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1)
  const firstSession = router.currentRoute.value.query.batch_session_id
  const taskRow = (task: string) => page.get('[data-testid="packaging-material-table"]').findAll('tbody tr')
    .find(row => row.text().includes('HT-' + task))!
  const firstQty = () => taskRow('one').get<HTMLInputElement>('input[aria-label="实际采购数量"]')
  expect(page.get('[data-testid="packaging-material-table"] thead th').text()).toBe('生产任务单号')
  expect(firstQty().element.disabled).toBe(false)
  await firstQty().setValue('12')

  await choose(page, ['one', 'two'])
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith(sources.slice(2), ['group-one'], firstSession)
  expect(api.fetchPackagingPurchasePage).not.toHaveBeenCalled()
  expect(api.preparePackagingPurchase).not.toHaveBeenCalled()
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1)
  expect(taskRow('two').text()).toContain('纸箱-two')
  const headings = page.get('[data-testid="packaging-material-table"]').findAll('thead th').map(cell => cell.text())
  expect(headings).not.toContain('BOM')
  expect(taskRow('two').text()).not.toContain('BOM-two')
  expect(headings.filter(label => label === '颜色')).toHaveLength(1)
  expect(headings).not.toContain('材质')
  const actionColumn = headings.indexOf('需求操作')
  expect(actionColumn).toBeGreaterThan(-1)
  const actionCell = taskRow('two').findAll('td')[actionColumn]!
  expect(actionCell.classes()).not.toContain('el-table-fixed-column--right')
  expect(actionCell.text()).toBe('更多')
  expect(actionCell.get('button').attributes('aria-label')).toContain('纸箱-two')
  const cells = taskRow('two').findAll('td').map(cell => cell.text())
  for (const [field, value] of [['物料信息', '纸箱-two + 瓦楞纸'], ['规格', '20×30'], ['颜色', '白色'], ['印刷版本', '客户版 A'], ['单位', '个']] as const) {
    expect(cells[headings.indexOf(field)]).toBe(value)
  }
  expect(page.find('[aria-label="单价计价方式"]').exists()).toBe(false)
  expect(taskRow('two').get<HTMLInputElement>('input[aria-label="采购单价"]').element.disabled).toBe(false)
  expect(firstQty().element.value).toBe('12')
  expect(router.currentRoute.value.query.batch_session_id).toBe(firstSession)
  expect(router.currentRoute.value.query.group_ids).toEqual(['group-one', 'group-two'])
  expect(page.text()).not.toContain('分类')
})

it.each([
  { scenario: '全部换规格', original: '0', replacement: '20', expected: ['A', 'B1', 'C', 'D'] },
  { scenario: '保留两种规格', original: '10', replacement: '10', expected: ['A', 'B', 'B1', 'C', 'D'] },
  { scenario: '再次调整拆出的规格', original: '10', replacement: '0', expected: ['A', 'B', 'B2', 'C', 'D'] },
])('重新打开采购页后，$scenario 的包材仍在原位置，独立新增行在末尾', async ({ original, replacement, expected }) => {
  const g = group('one')
  const template = g.progress.lines[0]!
  const line = (id: string, line_number: number, remaining = '20', parent?: string): PurchaseGroupProgressLine => ({
    ...template, id, line_number, remaining_purchase_quantity: remaining,
    source_snapshot: { ...template.source_snapshot, part_name_snapshot: id, packaging_replaces_line_id: parent },
  })
  // API 按写入顺序返回行，D 是单独新增的包材。
  g.progress.lines = [line('A', 1), line('B', 2, original), line('C', 3), line('D', 4), line('B1', 5, replacement, 'B')]
  if (replacement === '0') g.progress.lines.push(line('B2', 6, '10', 'B1'))
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-etag"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  const table = page.get('[data-testid="packaging-material-table"]')
  const nameColumn = table.findAll('thead th').findIndex(cell => cell.text() === '物料信息')
  expect(table.findAll('tbody tr').map(row => row.findAll('td')[nameColumn]!.text())).toEqual(expected.map(name => name + ' + 瓦楞纸'))
})

it('统一交期填到所有可编辑明细，单行仍可调整', async () => {
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=' + session)
  const bulk = page.get<HTMLInputElement>('input[aria-label="统一交期"]')
  const dates = page.findAll<HTMLInputElement>('input[aria-label="采购交期"]')

  await bulk.setValue('2026-12-16')
  await flushPromises()
  expect(dates.map(date => date.element.value)).toEqual(['2026-12-16', '2026-12-16'])

  await dates[0]!.setValue('2026-12-17')
  await flushPromises()
  expect(dates.map(date => date.element.value)).toEqual(['2026-12-17', '2026-12-16'])
  expect(bulk.element.value).toBe('')
})

it('续填时保留本批草稿和对应任务，满量行收起后仍可统一确认', async () => {
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one', true)], etag: '"saved-etag"' })
  const { page } = await open('/packaging-purchases/batch?batch_session_id=' + session)
  expect(api.fetchPackagingPurchasePage).toHaveBeenCalledWith([], session)
  expect(page.get('[data-testid="packaging-material-table"]').text()).toContain('暂无待采购包材')
  expect(page.text()).toContain('已保存 1 张供应商草稿')
  const confirm = page.findAll('button').find(button => button.text() === '统一确认采购')!
  expect(confirm.element.disabled).toBe(false)
  await choose(page, [])
  expect(page.getComponent(ElSelect).props('modelValue')).toEqual(['one'])
  expect(api.preparePackagingPurchase).not.toHaveBeenCalled()
})

const carton = { id: 'catalog', name: '纸箱', category_key: 'PACKAGING', template_key: 'CARTON', updated_at: 'v1', spray_enabled: false }
function prepareCatalogOptions() {
  vi.mocked(api.fetchPackagingMaterials).mockResolvedValue([carton])
  vi.mocked(api.fetchPackagingMaterialOptions).mockResolvedValue({
    categories: [{ key: 'PACKAGING', label: '包材', templates: [{ key: 'CARTON', label: '纸箱', supports_spray: false,
      fields: [{ key: 'size', label: '长宽高尺寸', kind: 'text' }] }] }], spray_fields: [], units: [], warehouses: [],
  })
  vi.mocked(api.fetchPackagingMaterial).mockResolvedValue({ etag: '"catalog-v1"', data: {
    ...carton, base_warehouse_id: null, semi_warehouse_id: null,
    values: [{ id: 'size-id', scope: 'BASE', field_key: 'size', value: '40×25×30', parent_id: null }],
    units: [{ id: 'allowed-unit', unit_id: 'unit-id', unit_name: '个', scope: 'BASE' }],
  } })
}

function button(page: VueWrapper, label: string) {
  return page.findAll('button').find(button => button.text() === label)!
}
async function rowMenu(page: VueWrapper, task = 'one') {
  const trigger = page.get(`button[aria-label="HT-${task} 纸箱-${task}的更多操作"]`)
  await trigger.trigger('click')
  const menuSelector = `[role="menu"][aria-labelledby="${trigger.attributes('id')}"]`
  await vi.waitFor(() => expect(document.querySelector(menuSelector)).not.toBeNull())
  return Array.from(document.querySelectorAll<HTMLElement>(menuSelector + ' [role="menuitem"]'))
}

async function chooseAction(page: VueWrapper, label: string) {
  const items = await rowMenu(page)
  const item = items.find(item => item.textContent?.trim() === label)
  expect(item).toBeDefined()
  item!.click()
  await flushPromises()
}

async function chooseActualCarton(page: VueWrapper) {
  page.findAllComponents(ElSelect).find(s => s.attributes('aria-label') === '实际包材' || s.find('input[aria-label="实际包材"]').exists())!.vm.$emit('change', 'catalog')
  await flushPromises()
  const size = page.findAllComponents(ElSelect).find(s => s.attributes('aria-label') === '长宽高尺寸' || s.find('input[aria-label="长宽高尺寸"]').exists())!
  expect(size.props('allowCreate')).toBe(false)
  size.vm.$emit('change', '40×25×30')
  await flushPromises()
}

it('无 BOM 包材时按对应产品的订单数量新增目录包材', async () => {
  prepareCatalogOptions()
  const empty = group('one')
  empty.progress.lines = []
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [empty], etag: '"page-v1"' })
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [group('one')], etag: '"page-v2"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  await button(page, '新增包材').trigger('click')
  await flushPromises()
  await chooseActualCarton(page)
  await page.get('input[aria-label="每份包材装成品数"]').setValue('8')
  expect(page.get<HTMLInputElement>('input[aria-label="包材需求量"]').element.value).toBe('125')
  await button(page, '保存需求').trigger('click')
  await flushPromises()
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-v1"', {
    operation: 'add', group_id: 'group-one', product_line_id: 'product-one', material_catalog_id: 'catalog', catalog_version: 'v1',
    attributes: { size: '40×25×30' }, unit_id: 'unit-id', units_per_box: '8',
  })
  expect(page.text()).toContain('纸箱-one')
})

it('已购20箱、原规格保留10箱时只对剩余700件计算新规格需求', async () => {
  prepareCatalogOptions()
  const g = group('one')
  const old = g.progress.lines[0]!
  Object.assign(old, { required_quantity: '100', planned_purchase_quantity: '20', purchased_quantity: '20', remaining_purchase_quantity: '80' })
  Object.assign(old.source_snapshot, { source_quantity_field: 'units_per_box', source_quantity_text: '10' })
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-v1"' })
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [g], etag: '"page-v2"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  await chooseAction(page, '调整包材')
  await chooseActualCarton(page)
  await page.get('input[aria-label="原规格继续采购量"]').setValue('10')
  await page.get('input[aria-label="每份包材装成品数"]').setValue('8')
  expect(page.get<HTMLInputElement>('input[aria-label="包材需求量"]').element.value).toBe('88')
  await page.get('input[aria-label="包材需求量"]').setValue('90')
  await button(page, '保存需求').trigger('click')
  await flushPromises()
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-v1"', expect.objectContaining({
    operation: 'adjust', line_id: 'line-one', keep_quantity: '10', units_per_box: '8', required_quantity: '90',
  }))
  await chooseAction(page, '无需采购')
  await button(page, '确认无需采购').trigger('click')
  expect(api.writePackagingRequirement).toHaveBeenLastCalledWith(['group-one'], session, '"page-v2"', {
    operation: 'skip', group_id: 'group-one', product_line_id: 'product-one', line_id: 'line-one',
  })
})

it('原品名的 BOM 尺寸可以直接保存，只在本行的原品名下列为选项', async () => {
  prepareCatalogOptions()
  const g = group('one')
  g.progress.lines[0]!.source_snapshot.material_selection_snapshot = {
    schema_version: 1, catalog_id: 'catalog', catalog_version: 'old', name: '纸箱', category_key: 'PACKAGING',
    template_key: 'CARTON', scope: 'BASE', processing_state: 'RAW', processing_stage: 'RAW',
    attributes: { size: '108*79' }, unit_id: 'unit-id', unit_name: '个', display_name: '纸箱 / 108*79 / 个',
  }
  const detail = await api.fetchPackagingMaterial('catalog')
  vi.mocked(api.fetchPackagingMaterials).mockResolvedValue([carton, { ...carton, id: 'other', name: '其他纸箱' }])
  vi.mocked(api.fetchPackagingMaterial).mockImplementation(async id => ({ ...detail, data: { ...detail.data, id } }))
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-v1"' })
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [g], etag: '"page-v2"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  const select = (label: string) => page.findAllComponents(ElSelect).find(s => s.find(`input[aria-label="${label}"]`).exists())!
  const sizes = () => select('长宽高尺寸').findAllComponents(ElOption).map(option => option.props('value'))
  await chooseAction(page, '调整包材')
  expect(sizes()).toContain('108*79')
  expect(select('长宽高尺寸').props('modelValue')).toBe('108*79')
  await button(page, '保存需求').trigger('click')
  await flushPromises()
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-v1"', expect.objectContaining({
    line_id: 'line-one', material_catalog_id: 'catalog', attributes: { size: '108*79' },
  }))
  expect(addMaterialAttributeValue).not.toHaveBeenCalled()
  await chooseAction(page, '调整包材')
  select('实际包材').vm.$emit('change', 'other')
  await flushPromises()
  expect(sizes()).toEqual(['40×25×30'])
})

it('有维护权限时输入新尺寸只追加属性并用新版本保存实际包材', async () => {
  canEditCatalog = true
  prepareCatalogOptions()
  const initial = await api.fetchPackagingMaterial('catalog')
  vi.mocked(addMaterialAttributeValue).mockResolvedValue({ etag: '"catalog-v2"', data: {
    ...initial.data, updated_at: 'v2', values: [...initial.data.values, { id: 'new-size', scope: 'BASE', field_key: 'size', value: '90×40×30', parent_id: null }],
  } })
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [group('one')], etag: '"page-v2"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  await button(page, '新增包材').trigger('click')
  await flushPromises()
  const select = (label: string) => page.findAllComponents(ElSelect).find(s => s.find('input[aria-label="' + label + '"]').exists())!
  select('实际包材').vm.$emit('change', 'catalog')
  await flushPromises()
  expect(select('长宽高尺寸').props('allowCreate')).toBe(true)
  select('长宽高尺寸').vm.$emit('change', '90×40×30')
  await flushPromises()
  expect(addMaterialAttributeValue).toHaveBeenCalledWith('catalog', { scope: 'BASE', field_key: 'size', value: '90×40×30' }, '"catalog-v1"')
  await page.get('input[aria-label="包材需求量"]').setValue('15')
  await button(page, '保存需求').trigger('click')
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-etag"', expect.objectContaining({
    catalog_version: 'v2', attributes: { size: '90×40×30' }, required_quantity: '15',
  }))
})

it('按产品展开尚未下单的历史合并行，已下单的历史合并行显示原因', async () => {
  const g = group('one')
  const combined = g.progress.lines[0]!
  combined.source_snapshot.source_contributions = ['a', 'b'].map(id => ({
    bom_id: 'bom-' + id, bom_line_id: 'bom-line-' + id, product_line_id: id, product_name: id,
    product_color: '', required_quantity: '10', source_unit_text: '个',
  }))
  combined.can_separate_packaging = true
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-etag"' })
  const locked = group('one')
  locked.progress.lines[0]!.source_snapshot.source_contributions = combined.source_snapshot.source_contributions
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [locked], etag: '"page-v2"' })
  const { page } = await open('/packaging-purchases/batch?group_ids=group-one&batch_session_id=' + session)
  const initialMenu = await rowMenu(page)
  expect(initialMenu.map(item => item.textContent?.trim())).toEqual(['按产品展开'])
  initialMenu[0]!.click()
  await flushPromises()
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-etag"', {
    operation: 'separate', group_id: 'group-one', product_line_id: 'product-one', line_id: 'line-one',
  })
  const updatedMenu = await rowMenu(page)
  expect(updatedMenu.map(item => item.textContent?.trim())).toEqual(['剩余全部无需采购'])
  expect(updatedMenu[0]!.title).toContain('已下单的数量无法分摊')
  updatedMenu[0]!.click()
  await flushPromises()
  expect(page.text()).toContain('这条合并行全部产品')
})
