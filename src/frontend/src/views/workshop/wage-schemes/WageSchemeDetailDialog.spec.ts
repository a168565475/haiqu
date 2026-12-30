import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import WageSchemeDetailDialog from './WageSchemeDetailDialog.vue'

const api = vi.hoisted(() => ({ detail: vi.fn(), withdraw: vi.fn() }))
const router = vi.hoisted(() => ({ push: vi.fn() }))
const auth = vi.hoisted(() => ({
  employeeId: 'employee-me',
  isSuperuser: false,
  permissions: new Set<string>(),
}))

vi.mock('vue-router', () => ({
  useRouter: () => router,
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { get is_superuser() { return auth.isSuperuser }, employee: { id: auth.employeeId } },
    hasPermission: (permission: string) => auth.permissions.has(permission),
  }),
}))

vi.mock('@/api/workshopReporting', () => ({
  fetchWageScheme: api.detail,
  withdrawWageScheme: api.withdraw,
}))

const scheme = {
  id: 'scheme-1',
  scheme_number: 'GJFA-20260918-001',
  status: 'APPROVED',
  status_display: '已批准',
  can_create_change: true,
  lines: [{
    id: 'line-1', line_number: 1, operation_name: '下料', operation_number: 'GX-001',
    display_name: '床头管', display_label: '床头管-铁-硬管-25*25-770mm',
    production_description: '按定位线精准下料', unit_name: '件',
    previous_price: '2.0000', revised_price: '2.2000', declared_price: '2.2000',
    required_quantity: '10.0000', completed_quantity: '3.0000',
    source_products: [{ color: '红色', material: '铁', quantity: 1000, unit: '张' },
      { color: '蓝色', material: '铁', quantity: 1000, unit: '张' }],
    completed_amount: '5.5000', estimated_amount: '22.0000',
    status: 'ACTIVE', note: '首件确认后批量制作',
  }],
  events: [{
    id: 'event-1', action: 'APPROVED', action_display: '已批准', actor: '王主管', scheme_revision: 2,
    comment: '同意执行', created_at: '2026-09-18T15:20:00+08:00',
  }],
}

beforeEach(() => {
  auth.isSuperuser = false
  auth.permissions = new Set([
    'workshop_reporting.change_wagescheme',
    'workshop_reporting.submit_wagescheme',
  ])
  api.detail.mockResolvedValue({ data: scheme, etag: '"1"' })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

describe('工价详情弹窗', () => {
  it.each([['employee-me', true], ['employee-other', false]])('退回的工价写明原因，只有能改的人有修改按钮（申请人 %s）', async (creator, editable) => {
    api.detail.mockResolvedValueOnce({
      data: { ...scheme, status: 'RETURNED', status_display: '已退回', can_create_change: false, created_by_id: creator, created_by: '申请人甲',
        events: [{ ...scheme.events[0], action: 'RETURNED', comment: '单价太高' }] },
      etag: '"3"',
    })
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    const reason = document.querySelector('[data-testid="wage-return-reason"]')!
    expect(reason.textContent).toContain('退回原因：单价太高')
    expect(reason.textContent?.includes('由申请人甲改好再提交')).toBe(!editable)
    const edit = document.querySelector<HTMLButtonElement>('[data-testid="wage-scheme-edit-button"]')
    expect(Boolean(edit)).toBe(editable)
    if (edit) {
      edit.click()
      await flushPromises()
      expect(router.push).toHaveBeenCalledWith({ name: 'wage-scheme-change', params: { schemeId: 'scheme-1' } })
    }
    wrapper.unmount()
  })

  it('待审批的原提交人从详情直接打开原申请修改', async () => {
    api.detail.mockResolvedValueOnce({
      data: { ...scheme, status: 'PENDING_APPROVAL', can_withdraw: true, can_create_change: false, scope_craft: { plan_category: 'CUTTING' }, lines: [{
        ...scheme.lines[0], counting_mode: 'GROUP', counting_mode_display: '按组', cutting_components: [
          { component_identity: 'front', name: '床面', quantity_per_group: 1, unit: '片' },
          { component_identity: 'side', name: '侧片', quantity_per_group: 2, unit: '片' },
        ],
      }] }, etag: '"2"',
    })
    api.withdraw.mockResolvedValueOnce({
      data: { ...scheme, status: 'DRAFT', can_withdraw: false, can_create_change: false }, etag: '"3"',
    })
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(document.body.querySelector('.cutting-group-cell')?.textContent?.trim()).toBe('床面+1')
    expect(document.body.querySelector('.wage-detail-dialog__table')?.textContent).toContain('按套')
    const edit = [...document.body.querySelectorAll<HTMLButtonElement>('.wage-detail-dialog__footer button')]
      .find(button => button.textContent?.trim() === '修改')
    expect(edit).toBeDefined()
    edit!.click()
    await flushPromises()
    expect(api.withdraw).toHaveBeenCalledExactlyOnceWith('scheme-1', '"2"')
    expect(router.push).toHaveBeenCalledExactlyOnceWith({ name: 'wage-scheme-change', params: { schemeId: 'scheme-1' } })
    wrapper.unmount()
  })

  it('将表格颜色与超紧凑行高直接覆盖到 ElTable', () => {
    const source = readFileSync(resolve(process.cwd(), 'src/views/workshop/wage-schemes/WageSchemeDetailDialog.vue'), 'utf8')
    expect(source).toMatch(/\.wage-detail-dialog__table\s*\{[\s\S]*?--el-table-header-bg-color:\s*var\(--erp-table-header-fill\);/)
    expect(source).toMatch(/\.wage-detail-dialog__table\s*\{[\s\S]*?--el-table-border-color:\s*var\(--erp-table-grid\);/)
    expect(source).toMatch(/\.wage-detail-dialog__table\s*\{[\s\S]*?--el-table-row-hover-bg-color:\s*var\(--erp-color-hover\);/)
    expect(source).toMatch(/\.el-table__body tr:hover > td\.el-table__cell\s*\{[\s\S]*?background:\s*var\(--erp-color-hover\) !important;/)
    expect(source).toMatch(/\.el-table__body tr\s*\{[\s\S]*?height:\s*36px !important;/)
    expect(source).toMatch(/\.el-table__body-wrapper td\.el-table__cell\s*\{[\s\S]*?box-sizing:\s*border-box;[\s\S]*?height:\s*36px !important;/)
    expect(source).not.toContain('max-height="calc(100% - 34px)"')
    expect(source).toContain(':max-height="tableMaxHeight"')
    expect(source).toContain('label="状态" width="72" align="center"')
    expect(source).not.toContain('height="100%"')
    expect(source).not.toContain('prop="operation_number"')
    expect(source).not.toContain('prop="line_number"')
    expect(source).toContain('prop="display_name" label="名称 / 部位" min-width="215"')
    expect(source).toContain('prop="operation_name" label="申报工序" min-width="100"')
    expect(source).toContain('label="颜色" min-width="136"')
    expect(source).toContain('prop="order_quantity" label="订单量" min-width="110"')
    expect(source).toContain('prop="production_description" label="制作工序描述" min-width="154"')
    expect(source).toContain('prop="note" label="备注" min-width="120"')
    expect(source).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\);/)
    expect(source).not.toMatch(/grid-template-columns:\s*minmax\(0, 1fr\) \d+px;/)
    expect(source).toMatch(/\.el-table__header-wrapper \.cell\s*\{\s*white-space:\s*nowrap;/)
  })

  it('按统一窗口展示规范表格，并为可变更方案提供变更入口', async () => {
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()

    const dialog = document.body.querySelector('[data-testid="wage-scheme-detail-dialog"]')
    expect(api.detail).toHaveBeenCalledWith('scheme-1')
    expect(dialog?.textContent).toContain('工价详情')
    expect(dialog?.textContent).toContain('工价明细')
    expect(dialog?.textContent).not.toContain('审批记录')
    expect(dialog?.textContent).not.toContain('基本信息')
    expect(dialog?.textContent).not.toContain('内容版本')
    expect(dialog?.textContent).not.toContain('单位')
    expect(dialog?.textContent).not.toContain('工序编号')
    expect(dialog?.textContent).not.toContain('序号')
    expect(dialog?.textContent).not.toContain('GX-001')
    expect(dialog?.textContent).toContain('按定位线精准下料')
    expect(dialog?.textContent).toContain('首件确认后批量制作')
    expect(dialog?.textContent).not.toContain('保存草稿')
    expect(dialog?.textContent).toContain('关闭')
    expect(dialog?.textContent).toContain('变更')
    expect(dialog?.classList.contains('app-window-dialog')).toBe(true)
    expect(dialog?.querySelectorAll('.wage-detail-dialog__table')).toHaveLength(1)
    expect(dialog?.querySelector('.wage-detail-dialog__section--events')).toBeNull()
    expect(dialog?.textContent).not.toContain('同意执行')
    expect(dialog?.querySelector('.wage-status-tag.is-success')).not.toBeNull()

    const headers = Array.from(dialog?.querySelectorAll('.wage-detail-dialog__table th') || [])
      .map(cell => cell.textContent?.trim())
      .filter(Boolean)
    expect(headers).toEqual([
      '名称 / 部位', '颜色', '订单量', '申报工序', '制作工序描述', '单价', '每件做几次', '每件工价',
      '需完成次数', '已完成次数', '已完成金额', '金额总计', '状态',
      '以往工价', '修改工价', '备注',
    ])
    const nameCell = dialog?.querySelector('.el-table__body tbody tr:first-child td:first-child .cell')
    expect(nameCell?.textContent?.trim()).toBe(scheme.lines[0]!.display_label)
    expect(nameCell?.classList.contains('el-tooltip')).toBe(false)
    const rowCells = Array.from(dialog?.querySelectorAll('.el-table__body tbody tr:first-child td') || [])
      .map(cell => cell.textContent?.trim())
    expect(rowCells.slice(1, 3)).toEqual(['红色 +1', '2,000 张'])
    expect(rowCells.slice(8, 12)).toEqual(['10', '3', '¥5.5', '¥22'])
    expect(dialog?.textContent).toContain('¥2.2')
    expect(dialog?.textContent).not.toContain('¥2.2000')

    const table = dialog?.querySelector<HTMLElement>('.wage-detail-dialog__table')
    const headerCell = table?.querySelector<HTMLElement>('th.el-table__cell')
    const bodyCell = table?.querySelector<HTMLElement>('td.el-table__cell')
    expect(getComputedStyle(table!).getPropertyValue('--el-table-header-bg-color').trim()).toBe('var(--erp-table-header-fill)')
    expect(getComputedStyle(table!).getPropertyValue('--el-table-border-color').trim()).toBe('var(--erp-table-grid)')
    expect(getComputedStyle(table!).getPropertyValue('--el-table-row-hover-bg-color').trim()).toBe('var(--erp-color-hover)')
    expect(getComputedStyle(headerCell!).height).toBe('44px')
    expect(headerCell!.style.background).toBe('var(--erp-table-header-fill)')
    expect(getComputedStyle(bodyCell!).height).toBe('36px')
    expect(table?.style.maxHeight).toBe('560px')

    const changeButton = document.body.querySelector<HTMLButtonElement>('[data-testid="wage-scheme-change-button"]')
    expect(changeButton).not.toBeNull()
    changeButton?.click()
    await flushPromises()
    expect(router.push).toHaveBeenCalledWith({
      name: 'wage-scheme-change',
      params: { schemeId: 'scheme-1' },
    })

    wrapper.unmount()
  })

  it('非已批准方案或权限不足时不显示变更入口', async () => {
    api.detail.mockResolvedValueOnce({
      data: { ...scheme, status: 'RETURNED', status_display: '已退回' },
      etag: '"2"',
    })
    const returnedWrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="wage-scheme-change-button"]')).toBeNull()
    returnedWrapper.unmount()

    auth.permissions.delete('workshop_reporting.submit_wagescheme')
    api.detail.mockResolvedValueOnce({ data: scheme, etag: '"3"' })
    const unauthorizedWrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(document.body.querySelector('[data-testid="wage-scheme-change-button"]')).toBeNull()
    unauthorizedWrapper.unmount()
  })

  it.each([null, undefined])('统计值为 %s 时保留缺失提示，不显示为零', async (missing) => {
    api.detail.mockResolvedValueOnce({
      data: {
        ...scheme,
        lines: [
          { ...scheme.lines[0], completed_quantity: missing, completed_amount: missing, estimated_amount: missing },
          { ...scheme.lines[0], id: 'line-2', completed_quantity: '0.0000', completed_amount: '0.0000', estimated_amount: '0.0000' },
        ],
      },
      etag: '"4"',
    })
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()

    const rows = document.body.querySelectorAll('.wage-detail-dialog__table .el-table__body tbody tr')
    expect(Array.from(rows[0]!.querySelectorAll('td')).slice(9, 12).map(cell => cell.textContent?.trim()))
      .toEqual(['—', '—', '—'])
    expect(Array.from(rows[1]!.querySelectorAll('td')).slice(9, 12).map(cell => cell.textContent?.trim()))
      .toEqual(['0', '¥0', '¥0'])

    wrapper.unmount()
  })

  it('明细为空时显示表格空态，不再显示审批记录区域', async () => {
    api.detail.mockResolvedValueOnce({
      data: { ...scheme, lines: [], events: [] },
      etag: '"4"',
    })
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()

    const dialog = document.body.querySelector('[data-testid="wage-scheme-detail-dialog"]')
    expect(dialog?.textContent).toContain('暂无工价明细')
    expect(dialog?.textContent).not.toContain('审批记录')
    expect(dialog?.querySelector('.wage-detail-dialog__section--events')).toBeNull()

    wrapper.unmount()
  })

  it('加载失败时显示错误和重试入口，重试后展示接口返回的统计字段', async () => {
    api.detail.mockRejectedValueOnce({ response: { data: { error: { message: '暂时无法读取工价。' } } } })
    const wrapper = mount(WageSchemeDetailDialog, {
      attachTo: document.body,
      props: { modelValue: true, schemeId: 'scheme-1' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()

    const dialog = document.body.querySelector('[data-testid="wage-scheme-detail-dialog"]')
    expect(dialog?.textContent).toContain('暂时无法读取工价。')
    expect(dialog?.querySelector('.wage-detail-dialog__table')).toBeNull()
    dialog?.querySelector<HTMLButtonElement>('.el-alert button')?.click()
    await flushPromises()
    expect(api.detail).toHaveBeenCalledTimes(2)
    expect(dialog?.textContent).toContain('¥5.5')
    expect(dialog?.querySelector('.el-alert')).toBeNull()

    wrapper.unmount()
  })
})
