import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it, vi } from 'vitest'
import { fetchProcurementInboundOrders } from '@/api/inventory'
import type { ProcurementInboundOrder, PurchaseReceivingSection } from '@/types/inventory'
import PurchaseInboundListView from './PurchaseInboundListView.vue'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }))
vi.mock('@/api/inventory', () => ({ fetchProcurementInboundOrders: vi.fn() }))

async function renderProgress(percent: string | null | undefined, receivingSections: { id: PurchaseReceivingSection; name: string }[] = [], workflowStatus = 'PENDING_QUALITY', sourceType = 'PRODUCTION', extra: Partial<ProcurementInboundOrder> = {}) {
  vi.mocked(fetchProcurementInboundOrders).mockResolvedValue([{
    id: 'order', order_number: 'CGDD-1', production_task_number: 'SC-1', source_number: 'DY-1', batch_number: 2,
    supplier_names: [], product_summary: [], supplier_summary: [],
    quantity_unit: 'MIXED', received_quantity: '1020', receipt_progress_percent: percent,
    receiving_sections: receivingSections, source_type: sourceType, remaining_line_count: workflowStatus === 'COMPLETED' ? 0 : 1, return_status: 'NONE',
    receiving_status: workflowStatus === 'COMPLETED' ? 'COMPLETED' : 'PARTIAL_RECEIVED',
    workflow_status: workflowStatus, pending_quality_count: workflowStatus === 'PENDING_QUALITY' ? 1 : 0,
    workflow_status_display: workflowStatus === 'COMPLETED' ? '已完成' : '待品质确认', updated_at: '2026-11-14T00:00:00Z',
    ...extra,
  }] as never)
  const wrapper = mount(PurchaseInboundListView, { attachTo: document.body, global: { plugins: [ElementPlus] } })
  await flushPromises()
  return wrapper
}

describe('采购入库列表显示到货进度', () => {
  it('任务直收不伪造采购批次，已收足时仍能从同一行再收布面', async () => {
    const wrapper = await renderProgress('100', [{ id: 'TUBE', name: '管材' }, { id: 'FABRIC', name: '面料' }], 'COMPLETED', 'PRODUCTION', {
      id: 'task', production_task_number: 'HT26220', task_receipts: true, order_number: '', batch_number: null, confirmed_batch_count: 2,
    })
    try {
      push.mockClear()
      const row = wrapper.get('.el-table__row')
      expect(row.get('td').text()).toBe('HT26220')
      expect(wrapper.get('thead').text()).not.toMatch(/采购单号|采购批次/)
      await row.trigger('click')
      expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-inbound-detail', params: { id: 'task' }, query: { task_receipts: '1' } })
      await wrapper.get('.more-action button').trigger('click')
      const actions = () => wrapper.findAllComponents({ name: 'ElDropdownItem' })
      await vi.waitFor(() => expect(actions().map(item => item.text())).toEqual(['查看详情', '管材入库', '面料入库']))
      actions()[2]!.vm.$emit('click')
      expect(push).toHaveBeenLastCalledWith({ name: 'material-purchase-direct-inbound', params: { taskId: 'task' }, query: { material_section: 'FABRIC' } })
    } finally { wrapper.unmount() }
  })
  it('任务单号下不显示入库批数，保留待质检单数和退货详情入口', async () => {
    const wrapper = await renderProgress('75', [], 'PENDING_QUALITY', 'PRODUCTION', {
      id: 'task', task_receipts: true, order_number: 'CG01、CG02', batch_number: null, confirmed_batch_count: 0, receipt_batch_count: 1, pending_quality_count: 3,
      return_status: 'PROCUREMENT_CONFIRMED',
    })
    try {
      push.mockClear()
      expect(wrapper.findAll('.el-table__row')).toHaveLength(1)
      expect(wrapper.get('.el-table__row td').text()).toBe('SC-1')
      expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('3 单')
      expect(wrapper.html()).not.toMatch(/CG01|CG02|采购批次/)
      await wrapper.get('.more-action button').trigger('click')
      const actions = () => wrapper.findAllComponents({ name: 'ElDropdownItem' })
      await vi.waitFor(() => expect(actions().map(item => item.text())).toEqual(['查看详情', '查看退货明细']))
      actions()[1]!.vm.$emit('click')
      expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-inbound-detail', params: { id: 'task' }, query: { task_receipts: '1', tab: 'returns' } })
    } finally { wrapper.unmount() }
  })
  it('直收后切回原有列表标签重新加载并保留筛选', async () => {
    const request = vi.mocked(fetchProcurementInboundOrders).mockClear().mockResolvedValue([])
    const wrapper = mount({
      components: { PurchaseInboundListView }, data: () => ({ active: true }),
      template: '<KeepAlive><PurchaseInboundListView v-if="active"/></KeepAlive>',
    }, { global: { plugins: [ElementPlus] } })
    try {
      await flushPromises()
      expect(request).toHaveBeenCalledTimes(1)
      await wrapper.get('input[aria-label="搜索采购入库"]').setValue('HT26220')
      await wrapper.setData({ active: false })
      await wrapper.setData({ active: true })
      await flushPromises()
      expect(request).toHaveBeenCalledTimes(2)
      expect(request).toHaveBeenLastCalledWith({ q: 'HT26220' })
    } finally { wrapper.unmount() }
  })
  it.each([['PRODUCTION', 'SC-1'], ['SAMPLE', 'DY-1']])('保留历史单和打样单 %s 的来源单号及采购单号，去掉采购批次列', async (sourceType, number) => {
    const wrapper = await renderProgress('25.0', [], 'PENDING_QUALITY', sourceType)
    try {
      const cells = wrapper.get('.el-table__body tbody tr').findAll('td').slice(0, 2)
      expect(cells.map(cell => cell.text())).toEqual([number, 'CGDD-1'])
      expect(wrapper.text()).not.toMatch(/采购批次|第 2 批/)
      expect(cells[0]!.get('strong').text()).toBe(number)
      expect(cells[1]!.find('strong').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })
  it('打样与生产任务同屏时仅打样行显示采购单号，打样仍进入原采购单收货', async () => {
    const base = { supplier_names: [], product_summary: [], supplier_summary: [], remaining_line_count: 1,
      receiving_status: 'PENDING_RECEIPT', workflow_status: 'PENDING_RECEIPT', pending_quality_count: 0, confirmed_batch_count: 0, return_status: 'NONE' }
    vi.mocked(fetchProcurementInboundOrders).mockResolvedValue([
      { ...base, id: 'task', task_receipts: true, source_type: 'PRODUCTION', order_number: 'CG01、CG02', production_task_number: 'HT26220' },
      { ...base, id: 'sample', source_type: 'SAMPLE', order_number: 'CG03', source_number: 'DY-1' },
    ] as never)
    const wrapper = mount(PurchaseInboundListView, { global: { plugins: [ElementPlus] } })
    try {
      push.mockClear()
      await flushPromises()
      const rows = wrapper.findAll('.el-table__row')
      expect(rows[0]!.findAll('td')[1]!.text()).toBe('—')
      expect(rows[1]!.findAll('td')[1]!.text()).toBe('CG03')
      expect(wrapper.html()).not.toMatch(/CG01|CG02|采购批次/)
      await rows[1]!.trigger('click')
      expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'material-purchase-inbound', params: { purchaseOrderId: 'sample' } })
    } finally { wrapper.unmount() }
  })
  it('采购入库有待质检批次时仍只显示详情和分区收货操作', async () => {
    const wrapper = await renderProgress('25.0', [{ id: 'D', name: '包材' }])
    try {
      const actions = wrapper.get('.more-action')
      expect(actions.findAll('button')).toHaveLength(1)
      expect(wrapper.findAllComponents({ name: 'ElDropdownItem' })).toHaveLength(0)
      await actions.get('button').trigger('click')
      await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).map(item => item.text()))
        .toEqual(['查看详情', '包材入库']))
      wrapper.findAllComponents({ name: 'ElDropdownItem' })[1]!.vm.$emit('click')
      expect(push).toHaveBeenCalledWith({
        name: 'material-purchase-inbound', params: { purchaseOrderId: 'order' }, query: { material_section: 'D' },
      })
    } finally { wrapper.unmount() }
  })
  it('点生产采购单行只打开详情，入库从分区按钮办理', async () => {
    const wrapper = await renderProgress('25.0', [{ id: 'A', name: '管材' }, { id: 'C', name: '面料、辅料' }])
    try {
      push.mockClear()
      await wrapper.get('.el-table__row').trigger('click')
      expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-inbound-detail', params: { id: 'order' } })
    } finally { wrapper.unmount() }
  })
  it('已完成采购单仍有操作菜单，菜单里只有查看详情', async () => {
    const wrapper = await renderProgress('100.0', [{ id: 'A', name: '管材' }], 'COMPLETED')
    try {
      expect(wrapper.get('[data-testid="receiving-status"]').text()).toBe('已完成')
      expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('—')
      await wrapper.get('.more-action button').trigger('click')
      await vi.waitFor(() => expect(wrapper.findAllComponents({ name: 'ElDropdownItem' }).map(item => item.text()))
        .toEqual(['查看详情']))
    } finally { wrapper.unmount() }
  })
  it.each(['0.0', '37.5', '99.9', '100.0'])('显示真实百分比 %s 和独立的收货、质检状态', async percent => {
    const wrapper = await renderProgress(percent)
    try {
      const progress = wrapper.findComponent({ name: 'ElProgress' })
      expect(progress.props('percentage')).toBe(Number(percent))
      expect(progress.props('strokeWidth')).toBe(10)
      expect(wrapper.get('[data-testid="receipt-progress"]').text()).toBe(`${Number(percent)}%`)
      expect(wrapper.get('[data-testid="receiving-status"]').text()).toBe('部分到货')
      expect(wrapper.get('[data-testid="remaining-receipt-lines"]').text()).toBe('1 项')
      expect(wrapper.get('[data-testid="pending-quality-batches"]').text()).toBe('1 批')
      expect(wrapper.text()).not.toContain('累计到货')
      expect(wrapper.text()).not.toContain('1,020')
      expect(wrapper.text()).not.toContain('多单位，查看明细')
    } finally { wrapper.unmount() }
  })

  it.each([null, undefined, '', 'bad', '-1', '101'])('未知或非法进度 %s 不显示虚假零进度', async percent => {
    const wrapper = await renderProgress(percent)
    try {
      expect(wrapper.findComponent({ name: 'ElProgress' }).exists()).toBe(false)
      expect(wrapper.get('[data-testid="receipt-progress-unknown"]').text()).toBe('待核对')
    } finally { wrapper.unmount() }
  })
})
