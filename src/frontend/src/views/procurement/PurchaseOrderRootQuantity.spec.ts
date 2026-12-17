import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/purchaseOrderReadDetail'
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue'
import PurchaseOrderDetailView from './PurchaseOrderDetailView.vue'
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue'

const route = vi.hoisted(() => ({ params: { id: 'order-1' }, name: 'purchase-order-detail', query: {} as Record<string, string> }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }), useRoute: () => route }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ identityReady: true, user: { id: 'user-1', is_superuser: true }, hasPermission: () => true, moduleCan: () => true }) }))
vi.mock('@/stores/pageTabs', () => ({ usePageTabsStore: () => ({ accountId: 'user-1', setTabTitle: vi.fn() }) }))
vi.mock('@/api/purchaseOrderReadDetail', () => ({ fetchPurchaseOrderReadDetail: vi.fn(), fetchInboundTaskDetail: vi.fn() }))

const line = { id: 'line-1', part_name: '上下脚管', raw_bar_length_m: '3.35', actual_bar_count: 808,
  source_unit_text: '米', actual_purchase_quantity: '2706.8000', unit_price: '2.5000', amount: '6767.0000',
  received_quantity: '2680.0000', accepted_quantity: '2646.5000', return_quantity: '33.5000',
  received_bar_count: 800, accepted_bar_count: 790, return_bar_count: 10 }
const inboundLine = { id: 'inbound-line-1', purchase_order_line_id: 'line-1', part_name_snapshot: '上下脚管',
  raw_bar_length_m: '3.35', source_unit_text_snapshot: '米', received_quantity: '2680.0000', accepted_quantity: '2646.5000',
  return_quantity: '33.5000', received_bar_count: 800, accepted_bar_count: 790, return_bar_count: 10 }
const order = { id: 'order-1', source_type: 'PRODUCTION', order_number: 'CGDD261020001', status: 'SUBMITTED', currency_code: 'CNY',
  total_amount: '6767.0000', lines: [line], inbounds: [{ id: 'inbound-1', status: 'CONFIRMED', lines: [inboundLine] }],
  returns: [{ id: 'return-1', status: 'COMPLETED', lines: [{ id: 'return-line-1', raw_bar_length_m: '3.35', quantity: '33.5000', unit: '米', return_bar_count: 10 }] }] }

describe('采购详情按采购单位', () => {
  beforeEach(() => {
    route.name = 'purchase-order-detail'
    route.query = {}
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockClear().mockResolvedValue(order as never)
  })
  it('管材首次直收展示完整任务 BOM，切回详情后补采购数量和入库批次随接口更新', async () => {
    route.name = 'purchase-inbound-detail'
    route.query = { task_receipts: '1' }
    const pipe = { ...line, id: 'pipe', section_title: '管材', source_unit_text: 'KG', receipt_quantity_mode: 'ROOTS',
      quantity_unit: '根', demand_quantity: '850', actual_purchase_quantity: null, supplier_name: '管材厂',
      received_quantity: '800', return_quantity: '10', accepted_quantity: '790' }
    const fabric = { id: 'fabric', part_name: '座面布', section_title: '面料', source_unit_text: '米', quantity_unit: '米',
      demand_quantity: '125', actual_purchase_quantity: null, received_quantity: '0', return_quantity: '0', accepted_quantity: '0' }
    const first = { ...order.inbounds[0], inbound_number: 'RK01', created_at: '2026-11-20', lines: [inboundLine] }
    const task = { ...order, order_number: '', production_task_number: 'HT26220', source_type_display: '直接入库', lines: [pipe, fabric], inbounds: [first],
      inbound_colors: { [inboundLine.purchase_order_line_id]: '藏青' } }
    const request = vi.mocked(api.fetchInboundTaskDetail).mockClear().mockResolvedValueOnce(task as never)
      .mockResolvedValueOnce({ ...task, order_number: 'CG01、CG02', source_type_display: '采购及直接入库', delivery_dates: ['2026-12-12', '2026-12-13'],
        completed_at: '2026-12-12', completed_by_name: '采购员甲',
        lines: [{ ...pipe, actual_purchase_quantity: '900' }, { ...fabric, received_quantity: '105' }],
        inbounds: [first, { ...first, id: 'other', inbound_number: 'RK02', created_at: '2026-11-21', lines: [] }],
      } as never)
    const wrapper = mount({
      components: { PurchaseOrderDetailView }, data: () => ({ active: true }),
      template: '<KeepAlive><PurchaseOrderDetailView v-if="active"/></KeepAlive>',
    }, { global: { stubs: { ElIcon: true, ElTag: true, ElTooltip: true, ElButton: true } } })
    try {
      await flushPromises()
      expect(request).toHaveBeenCalledExactlyOnceWith('order-1')
      expect(wrapper.get('.order-metadata').text()).toContain('直接入库')
      expect(wrapper.get('details').text()).toContain('藏青')
      await wrapper.get('#purchase-detail-tab-materials').trigger('click')
      expect(wrapper.findAll('h3').map(heading => heading.text())).toEqual(['管材', '面料'])
      const cells = (category: string) => wrapper.get(`[data-material-category="${category}"]`).findAll('tbody td.receipt-quantity').map(cell => cell.text())
      expect(wrapper.findAll('thead th').map(cell => cell.text()).slice(-5)).toEqual(['需求数量', '采购数量', '累计到货', '退货数量', '合格入库数量'])
      expect(cells('TUBE')).toEqual(['850 根', '—', '800 根', '10 根', '790 根'])
      expect(cells('FABRIC')).toEqual(['125 米', '—', '0 米', '0 米', '0 米'])
      await wrapper.setData({ active: false })
      await wrapper.setData({ active: true })
      await flushPromises()
      expect(request).toHaveBeenCalledTimes(2)
      expect(wrapper.get('.order-metadata').text()).toContain('采购及直接入库')
      expect(wrapper.html()).not.toMatch(/CG01|CG02|采购单号|采购批次|采购员甲|完成记录/)
      expect(wrapper.get('.order-metadata').text()).toContain('2026-12-12 ～ 2026-12-13')
      expect(cells('TUBE')).toEqual(['850 根', '900 根', '800 根', '10 根', '790 根'])
      expect(cells('FABRIC')[2]).toBe('105 米')
      await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
      expect(wrapper.findAll('.batch-label').map(item => item.text())).toEqual(['第 2 批', '第 1 批'])
      await wrapper.get('#purchase-detail-tab-inbounds').trigger('keydown', { key: 'End' })
      expect(wrapper.get('#purchase-detail-tab-returns').attributes('aria-selected')).toBe('true')
      await wrapper.get('#purchase-detail-tab-returns').trigger('keydown', { key: 'ArrowRight' })
      expect(wrapper.get('#purchase-detail-tab-materials').attributes('aria-selected')).toBe('true')
      expect(api.fetchPurchaseOrderReadDetail).not.toHaveBeenCalled()
    } finally { wrapper.unmount() }
  })
  it('任务的退货入口按退货单号和来源入库单直接追溯，仓库无需挑选采购单', async () => {
    route.name = 'purchase-inbound-detail'
    route.query = { task_receipts: '1', tab: 'returns' }
    vi.mocked(api.fetchInboundTaskDetail).mockResolvedValueOnce({ ...order, source_type_display: '采购入库',
      production_task_number: 'HT26220', returns: [
        { ...order.returns[0], return_number: 'TH01', inbound_number: 'RK01' },
        { ...order.returns[0], id: 'return-2', return_number: 'TH02', inbound_number: 'RK02', lines: [{ ...order.returns[0]!.lines[0], id: 'line-2' }] },
      ],
    } as never)
    const wrapper = mount(PurchaseOrderDetailView, { global: { stubs: { ElIcon: true, ElTooltip: true, ElTag: true } } })
    try {
      await flushPromises()
      expect(wrapper.get('#purchase-detail-tab-returns').attributes('aria-selected')).toBe('true')
      expect(wrapper.findAll('tbody tr').map(row => row.findAll('td').slice(0, 2).map(cell => cell.text()))).toEqual([['TH01', 'RK01'], ['TH02', 'RK02']])
      expect(wrapper.get('.order-metadata').text()).toContain('HT26220')
      expect(wrapper.html()).not.toContain(order.order_number)
      expect(api.fetchPurchaseOrderReadDetail).not.toHaveBeenCalled()
    } finally { wrapper.unmount() }
  })
  it('单独查看采购批次时标出已包含的直收，不能把根数当成公斤或再次相加', async () => {
    route.name = 'purchase-inbound-detail'
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [{
      ...line, source_unit_text: 'KG', receipt_quantity_mode: 'ROOTS', direct_received_quantity: '100',
      received_quantity: '150', received_bar_count: 150,
    }] } as never)
    const wrapper = mount(PurchaseOrderDetailView, { global: { stubs: {
      ElIcon: true, ElTag: true, ElTooltip: true, ElButton: true, PurchaseInboundHistory: true,
    } } })
    try {
      await flushPromises()
      await wrapper.get('#purchase-detail-tab-materials').trigger('click')
      expect(wrapper.findAll('tbody td.receipt-quantity')[1]!.text()).toBe('150 根（含直收 100 根）')
    } finally { wrapper.unmount() }
  })
  it('按根点收的批次保留公斤价格，到货、合格和退货用实点根数合计', async () => {
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [{
      ...line, receipt_quantity_mode: 'ROOTS', source_unit_text: 'KG', actual_purchase_weight_kg: '300',
      received_weight_kg: null, accepted_weight_kg: null, return_weight_kg: null,
    }], inbounds: [{ ...order.inbounds[0], lines: [{ ...inboundLine, source_unit_text_snapshot: 'KG',
      calculation_snapshot: { receipt_quantity_mode: 'ROOTS' } }] }] } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    try {
      for (const selector of ['tbody tr', 'tfoot tr']) {
        const cells = wrapper.get(selector).findAll('td')
        expect(cells[4]!.text()).toBe('300 kg')
        expect(cells.slice(7).map(cell => cell.text())).toEqual(['800 根', '790 根', '10 根'])
      }
      await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
      expect(wrapper.get('tbody tr').findAll('td').slice(5, 8).map(cell => cell.text())).toEqual(['800 根', '790 根', '10 根'])
    } finally { wrapper.unmount() }
  })
  it('仓库材料明细和页头不显示价格，保留原有数量、合计和退货单位', async () => {
    route.name = 'purchase-inbound-detail'
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, total_amount: '750.0000',
      lines: [{ ...line, source_unit_text: 'KG', actual_purchase_weight_kg: '300.0000', amount: '750.0000',
        received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' }],
      inbounds: [{ ...order.inbounds[0], lines: [{ ...inboundLine, source_unit_text_snapshot: 'KG', received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' }] }],
      returns: [{ ...order.returns[0], lines: [{ ...order.returns[0]!.lines[0], quantity: '10.2500', unit: 'KG' }] }],
    } as never)
    const wrapper = mount(PurchaseOrderDetailView, { global: { stubs: { ElIcon: true, ElTag: true, ElTooltip: true } } }); await flushPromises()
    try {
      expect(wrapper.findComponent(PurchaseInboundHistory).props('showPipeRoots')).toBe(false)
      await wrapper.get('#purchase-detail-tab-materials').trigger('click')
      const materials = wrapper.get('[aria-label="采购材料明细"].receipt-material-tables')
      expect(materials.findAll('thead th').map(cell => cell.text()).slice(-4)).toEqual(['采购数量', '累计到货', '退货数量', '合格入库数量'])
      expect(materials.findAll('tbody td.receipt-quantity').map(cell => cell.text())).toEqual(['300 kg', '250.5 kg', '10.25 kg', '240.25 kg'])
      expect(materials.get('.material-quantity-totals').findAll('span').map(item => item.text()))
        .toEqual(['采购数量 300 kg', '累计到货 250.5 kg', '退货数量 10.25 kg', '合格入库数量 240.25 kg'])
      for (const text of ['采购金额', '单价', '750.00', '查看采购表']) expect(wrapper.text()).not.toContain(text)
      await wrapper.get('#purchase-detail-tab-returns').trigger('click')
      expect(wrapper.get('[data-testid="detail-table-returns"] tbody tr').findAll('td')[5]!.text()).toBe('10.25 kg')
    } finally { wrapper.unmount() }
  })
  it('仓库详情在各次入库内套用材料分表并保留已知颜色和库位', async () => {
    route.name = 'purchase-inbound-detail'
    const carton = { ...inboundLine, id: 'carton', section_title_snapshot: '包材', source_unit_text_snapshot: '个', raw_bar_length_m: null,
      part_name_snapshot: '纸箱', warehouse_name: '包材仓', zone_name: '包材一区', location_number: 'C-12',
      material_attributes_snapshot: { fields: [{ key: 'carton', label: '箱规', value: '4 套/箱' }] } }
    const hardware = { ...carton, id: 'hardware', section_title_snapshot: '五金件', part_name_snapshot: '螺丝',
      material_attributes_snapshot: { fields: [{ key: 'thread', label: '螺纹规格', value: 'M6' }] } }
    const old = { ...order.inbounds[0], inbound_number: 'RK01', created_at: '2026-11-20', lines: [carton] }
    const latest = { ...old, id: 'latest', inbound_number: 'RK02', created_at: '2026-11-21', lines: [hardware, carton] }
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [
      { ...line, color: '藏青 19-4052', section_title: '包材', material_attributes_snapshot: carton.material_attributes_snapshot },
      { ...line, id: 'hardware-line', part_name: '螺丝', section_title: '五金件', material_attributes_snapshot: hardware.material_attributes_snapshot },
    ], inbounds: [old, latest] } as never)
    const wrapper = mount(PurchaseOrderDetailView, { global: { stubs: { ElIcon: true, ElTag: true, ElTooltip: true } } })
    try {
      await flushPromises()
      expect(vi.mocked(api.fetchPurchaseOrderReadDetail)).toHaveBeenCalledWith('order-1', { receiving: true })
      expect(wrapper.get('#purchase-detail-tab-inbounds').attributes('aria-selected')).toBe('true')
      expect(wrapper.findAllComponents(ReceiptRecordMaterialTables)).toHaveLength(2)
      const [newest, previous] = wrapper.findAll('details')
      expect(newest?.get('summary').text()).toContain('RK02')
      expect(newest?.findAll('h3').map(heading => heading.text())).toEqual(['五金件', '包材'])
      expect(newest?.get('[data-material-category="PACKAGING"]').text()).toContain('藏青 19-4052')
      expect(newest?.findAll('tbody td').slice(-2).map(cell => cell.text())).toEqual(['包材一区', 'C-12'])
      expect(previous?.findAll('h3').map(heading => heading.text())).toEqual(['包材'])
      await wrapper.get('#purchase-detail-tab-materials').trigger('click')
      const materialGroups = wrapper.findAll('[data-material-category]')
      expect(materialGroups.map(group => group.get('h3').text())).toEqual(['五金件', '包材'])
      expect(materialGroups[0]!.text()).not.toContain('箱规')
      expect(materialGroups[1]!.text()).toContain('4 套/箱')
    } finally { wrapper.unmount() }
  })
  it('采购入库缺失实收重量时明细与合计均不伪造零', async () => {
    route.name = 'purchase-inbound-detail'
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [{ ...line, source_unit_text: 'KG',
      actual_purchase_weight_kg: '300', received_bar_count: null, received_weight_kg: null }] } as never)
    const wrapper = mount(PurchaseOrderDetailView, { global: { stubs: { ElIcon: true, ElTag: true, ElTooltip: true } } }); await flushPromises()
    try {
      await wrapper.get('#purchase-detail-tab-materials').trigger('click')
      expect(wrapper.findAll('tbody td.receipt-quantity')[1]!.text()).toBe('—')
      expect(wrapper.get('.material-quantity-totals').text()).toContain('累计到货 —')
    } finally { wrapper.unmount() }
  })
  it('KG管材使用重量字段显示金额、到货、入库和合计，忽略不同值的米数字段', async () => {
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, total_amount: '750.0000',
      lines: [{ ...line, source_unit_text: 'KG', actual_purchase_quantity: '2706.8000', actual_purchase_weight_kg: '300.0000',
        amount: '750.0000', received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' }],
      inbounds: [{ ...order.inbounds[0], lines: [{ ...inboundLine, source_unit_text_snapshot: 'KG', received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' }] }],
      returns: [{ ...order.returns[0], lines: [{ ...order.returns[0]!.lines[0], quantity: '10.2500', unit: 'KG' }] }],
    } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    const cells = wrapper.get('[data-testid="detail-table-materials"] tbody tr').findAll('td')
    expect(cells.slice(4).map(cell => cell.text())).toEqual(['300 kg', '2.5 元/kg', '750.00', '250.5 kg', '240.25 kg', '10.25 kg'])
    expect(wrapper.text()).toContain('采购金额')
    expect(wrapper.text()).toContain('查看采购表')
    const totals = wrapper.get('tfoot tr').findAll('td')
    expect(totals[4]!.text()).toBe('300 kg')
    expect(totals[6]!.text()).toBe('750.00')
    expect(totals.slice(7).map(cell => cell.text())).toEqual(['250.5 kg', '240.25 kg', '10.25 kg'])
    await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
    expect(wrapper.get('[data-testid="detail-table-inbounds"] tbody tr').findAll('td').slice(5, 8).map(cell => cell.text()))
      .toEqual(['250.5 kg', '240.25 kg', '10.25 kg'])
    expect(wrapper.findComponent(ReceiptRecordMaterialTables).exists()).toBe(false)
    await wrapper.get('#purchase-detail-tab-returns').trigger('click')
    expect(wrapper.get('[data-testid="detail-table-returns"] tbody tr').findAll('td')[5]!.text()).toBe('10.25 kg')
    wrapper.unmount()
  })
  it('KG管材缺实收重量显示未知，普通KG材料使用原数量', async () => {
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [
      { ...line, source_unit_text: 'KG', actual_purchase_weight_kg: '300', received_weight_kg: null },
      { ...line, id: 'ordinary-kg', raw_bar_length_m: null, source_unit_text: 'KG', received_quantity: '12.25' },
    ] } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    const rows = wrapper.findAll('tbody tr')
    expect(rows[0]!.findAll('td')[7]!.text()).toBe('—')
    expect(rows[1]!.findAll('td')[7]!.text()).toBe('12.25 kg')
    expect(wrapper.get('tfoot tr').findAll('td')[7]!.text()).toBe('—')
    wrapper.unmount()
  })
  it('新目录管材按采购米数和米单价显示', async () => {
    const physical = { material_catalog_id: 'catalog-1' }
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order,
      lines: [{ ...line, ...physical }],
      inbounds: [{ ...order.inbounds[0], lines: [{ ...inboundLine, ...physical, source_unit_text_snapshot: '米' }] }],
      returns: [{ ...order.returns[0], lines: [{ ...order.returns[0]!.lines[0], material_catalog_id: 'catalog-1', quantity: '33.5', unit: '米' }] }],
    } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    const cells = wrapper.get('[data-testid="detail-table-materials"] tbody tr').findAll('td')
    expect(cells[4]!.text()).toBe('2,706.8 米')
    expect(cells[5]!.text()).toContain('元/米')
    expect(cells.slice(7).map(cell => cell.text())).toEqual(['2,680 米', '2,646.5 米', '33.5 米'])
    expect(wrapper.get('tfoot tr').findAll('td')[4]!.text()).toBe('2,706.8 米')
    await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
    expect(wrapper.get('[data-testid="detail-table-inbounds"] tbody tr').findAll('td').slice(5, 8).map(cell => cell.text()))
      .toEqual(['2,680 米', '2,646.5 米', '33.5 米'])
    await wrapper.get('#purchase-detail-tab-returns').trigger('click')
    expect(wrapper.get('[data-testid="detail-table-returns"] tbody tr').findAll('td')[5]!.text()).toBe('33.5 米')
    wrapper.unmount()
  })
  it('采购和收退合计均用采购米数，金额和米单价保持原计价口径', async () => {
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    const cells = wrapper.get('[data-testid="detail-table-materials"] tbody tr').findAll('td')
    expect(cells.slice(4).map(cell => cell.text())).toEqual(['2,706.8 米', '2.5 元/米', '6,767.00', '2,680 米', '2,646.5 米', '33.5 米'])
    const totals = wrapper.get('tfoot tr').findAll('td')
    expect(totals[4]!.text()).toBe('2,706.8 米'); expect(totals[7]!.text()).toBe('2,680 米')
    await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
    const inbound = wrapper.get('[data-testid="detail-table-inbounds"] tbody tr').findAll('td')
    expect(inbound.slice(5, 8).map(cell => cell.text())).toEqual(['2,680 米', '2,646.5 米', '33.5 米'])
    await wrapper.get('#purchase-detail-tab-returns').trigger('click')
    expect(wrapper.get('[data-testid="detail-table-returns"] tbody tr').findAll('td')[5]!.text()).toBe('33.5 米')
    wrapper.unmount()
  })
  it('管材与计数物料不同采购单位不合计，缺根数不改变米数', async () => {
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, lines: [
      { ...line, received_bar_count: null },
      { ...line, id: 'fabric', raw_bar_length_m: null, source_unit_text: '个', actual_purchase_quantity: '10.0000' },
    ] } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    const rows = wrapper.findAll('tbody tr')
    expect(rows[0]!.findAll('td')[7]!.text()).toBe('2,680 米')
    expect(rows[1]!.findAll('td')[4]!.text()).toBe('10 个')
    expect(wrapper.get('tfoot tr').findAll('td')[4]!.text()).toBe('—')
    wrapper.unmount()
  })
  it('待质检批次合格和退货保留未确认状态', async () => {
    vi.mocked(api.fetchPurchaseOrderReadDetail).mockResolvedValue({ ...order, inbounds: [{ ...order.inbounds[0], status: 'PENDING_QUALITY' }] } as never)
    const wrapper = shallowMount(PurchaseOrderDetailView); await flushPromises()
    await wrapper.get('#purchase-detail-tab-inbounds').trigger('click')
    const cells = wrapper.get('[data-testid="detail-table-inbounds"] tbody tr').findAll('td')
    expect(cells.slice(5, 8).map(cell => cell.text())).toEqual(['2,680 米', '—', '—'])
    wrapper.unmount()
  })
})
