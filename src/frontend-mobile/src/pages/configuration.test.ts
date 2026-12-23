import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import { Field } from 'vant'
import ConfigurationPage from './configuration.vue'

const mocks = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn(), detail: vi.fn(), update: vi.fn(), roster: vi.fn(), add: vi.fn(), permission: vi.fn(), push: vi.fn(), confirm: vi.fn(), success: vi.fn() }))
vi.mock('@/api/workshopEmployees', () => ({ fetchWorkshopEmployees: mocks.list, fetchWorkshopEmployeeOptions: mocks.options, fetchWorkshopEmployee: mocks.detail, updateWorkshopEmployee: mocks.update, setRosterHidden: mocks.roster, addLocalEmployee: mocks.add }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: mocks.permission, generation: 0 }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: mocks.push }) }))
vi.mock('vant', async original => ({ ...await original<typeof import('vant')>(), showConfirmDialog: mocks.confirm, showSuccessToast: mocks.success }))
const employee = { id: 'worker-1', name: '员工甲', employee_name: '员工甲', employee_code: 'E001', employee: 'worker-1', employee_status: 'ACTIVE', employee_archived: false, workshop: 'metal', workshop_name: '金工车间', position: '操作工', department: '生产部', roles: '车间员工', role_workshop: null, role_workshop_name: null, is_supervisor: false, status: 'ACTIVE', status_display: '任职中', can_edit: true, created_at: '', updated_at: '' }
const workshop = { id: 'metal', name: '金工车间', status: 'ACTIVE' }
let wrapper: VueWrapper | undefined
async function open() { wrapper = mount(ConfigurationPage, { attachTo: document.body }); await flushPromises(); return wrapper }
async function click(view: VueWrapper, text: string) {
  const button = view.findAll('button').find(item => item.text() === text)
  expect(button, `按钮 ${text}`).toBeDefined()
  await button!.trigger('click'); await flushPromises()
}
beforeEach(() => {
  vi.resetAllMocks()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  mocks.permission.mockReturnValue(true)
  mocks.list.mockResolvedValue({ data: [employee], meta: { page: 1, page_size: 20, total: 1, total_pages: 1 } })
  mocks.options.mockResolvedValue({ workshops: [workshop], editable_workshops: [workshop] })
  mocks.detail.mockResolvedValue({ data: employee, etag: '"v1"' })
  mocks.update.mockResolvedValue({ data: employee, etag: '"v2"' })
  mocks.roster.mockResolvedValue({ data: employee, etag: '"v2"' })
  mocks.add.mockResolvedValue({ data: employee, etag: '"v1"' })
  mocks.confirm.mockResolvedValue('confirm')
})
afterEach(() => { wrapper?.unmount(); wrapper = undefined; vi.runOnlyPendingTimers(); vi.useRealTimers(); document.body.innerHTML = '' })

describe('手机车间员工配置', () => {
  it('显示身份和车间字段，单车间不切换', async () => {
    const view = await open()
    for (const text of ['员工甲', '金工车间', '操作工', '生产部', '车间员工', '任职中']) expect(view.text()).toContain(text)
    expect(view.text()).not.toContain('E001')
    expect(view.find('[aria-label="筛选车间"]').exists()).toBe(false)
    expect(mocks.list).toHaveBeenCalledWith(expect.objectContaining({ position_state: 'ROLE_PENDING', roster: 'SHOWN' }), expect.any(AbortSignal))
  })
  it('无查看权限不请求名单，只有查看权或行不可编辑均隐藏写入口', async () => {
    mocks.permission.mockReturnValue(false)
    let view = await open()
    expect(view.text()).toContain('无权查看')
    expect(mocks.list).not.toHaveBeenCalled()
    view.unmount(); wrapper = undefined
    mocks.permission.mockImplementation((code: string) => code === 'workshop_config.view_workshopemployee')
    view = await open()
    expect(view.findAll('button').some(item => item.text() === '编辑')).toBe(false)
    expect(view.text()).not.toContain('批量设置')
    view.unmount(); wrapper = undefined
    mocks.permission.mockReturnValue(true)
    mocks.list.mockResolvedValue({ data: [{ ...employee, can_edit: false }], meta: { page: 1, total: 1, total_pages: 1 } })
    view = await open()
    expect(view.findAll('button').some(item => item.text() === '编辑')).toBe(false)
    expect(view.text()).not.toContain('批量设置')
  })
  it('批量勾选本页可编辑员工，按各自车间保存填写项和各人版本', async () => {
    const sewing = { id: 'sewing', name: '车缝车间', status: 'ACTIVE' }
    const pending = { ...employee, id: 'worker-2', employee_name: '员工乙', workshop: null, position: '', role_workshop: sewing.id, role_workshop_name: sewing.name }
    const readOnly = { ...employee, id: 'worker-3', employee_name: '员工丙', can_edit: false }
    mocks.options.mockResolvedValue({ workshops: [workshop, sewing], editable_workshops: [workshop, sewing] })
    mocks.list.mockResolvedValue({ data: [employee, pending, readOnly], meta: { page: 1, total: 3, total_pages: 1 } })
    mocks.detail.mockResolvedValueOnce({ data: employee, etag: '"v1"' }).mockResolvedValueOnce({ data: pending, etag: '"v2"' })

    const view = await open()
    await click(view, '批量设置')
    await click(view, '本页全选')
    expect(view.find('[aria-label="选择员工丙"]').exists()).toBe(false)
    expect(view.get<HTMLInputElement>('[aria-label="选择员工甲"]').element.checked).toBe(true)
    expect(view.get<HTMLInputElement>('[aria-label="选择员工乙"]').element.checked).toBe(true)
    await click(view, '设置所选（2 人）')
    await view.get('[aria-label="批量是否主管"]').setValue('true')
    await click(view, '保存设置')
    expect(view.text()).toContain('所选员工中有人还未设置岗位')
    expect(mocks.update).not.toHaveBeenCalled()

    await view.get('input[placeholder="请填写共同岗位"]').setValue('  操作组长  ')
    await click(view, '保存设置')
    expect(mocks.update.mock.calls).toEqual([
      ['worker-1', { position: '操作组长', is_supervisor: true }, '"v1"'],
      ['worker-2', { workshop: 'sewing', position: '操作组长', is_supervisor: true }, '"v2"'],
    ])
    expect(mocks.success).toHaveBeenCalledWith('已完成 2 人的设置')
    expect(view.text()).not.toContain('设置所选')
  })
  it('批量部分失败后列出员工姓名和原因，重试只保存未完成人员', async () => {
    const second = { ...employee, id: 'worker-2', employee_name: '员工乙' }
    mocks.list.mockResolvedValue({ data: [employee, second], meta: { page: 1, total: 2, total_pages: 1 } })
    mocks.detail.mockResolvedValueOnce({ data: employee, etag: '"v1"' }).mockResolvedValueOnce({ data: second, etag: '"v2"' })
    mocks.update.mockResolvedValueOnce({ data: employee }).mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: { error: { message: '记录已更新' } } } })

    const view = await open()
    await click(view, '批量设置')
    await view.get('[aria-label="选择员工甲"]').setValue(true)
    await view.get('[aria-label="选择员工乙"]').setValue(true)
    await click(view, '设置所选（2 人）')
    await view.get('input[placeholder="留空沿用原岗位"]').setValue('焊工')
    await click(view, '保存设置')
    expect(view.text()).toContain('已完成 1 人，1 人未完成')
    expect(view.text()).toContain('员工乙 · 记录已更新')
    expect(mocks.success).not.toHaveBeenCalled()
    mocks.detail.mockResolvedValueOnce({ data: second, etag: '"v3"' })

    await click(view, '重试未完成')
    expect(mocks.update.mock.calls).toEqual([
      ['worker-1', { position: '焊工' }, '"v1"'],
      ['worker-2', { position: '焊工' }, '"v2"'],
      ['worker-2', { position: '焊工' }, '"v3"'],
    ])
    expect(mocks.success).toHaveBeenCalledWith('已完成 1 人的设置')
  })
  it('编辑只保存车间、岗位和主管和原 ETag，身份只读', async () => {
    const view = await open(); await click(view, '编辑')
    const field = view.findAllComponents(Field).find(item => item.props('label') === '岗位')!
    await field.find('input').setValue('  组长  ')
    await view.get('[aria-label="是否主管"]').setValue('true')
    await click(view, '保存')
    expect(mocks.update).toHaveBeenCalledWith('worker-1', { workshop: 'metal', position: '组长', is_supervisor: true }, '"v1"')
    expect(mocks.success).toHaveBeenCalledOnce()
    expect(mocks.list).toHaveBeenCalledTimes(2)
  })
  it('角色待设置员工自动使用对应车间，编辑时不提供跨车间选择', async () => {
    const roleEmployee = {
      ...employee,
      workshop: null,
      workshop_name: '未安排',
      position: '',
      roles: '金工车间',
      role_workshop: 'metal',
      role_workshop_name: '金工车间',
    }
    mocks.list.mockResolvedValue({ data: [roleEmployee], meta: { page: 1, page_size: 20, total: 1, total_pages: 1 } })
    mocks.detail.mockResolvedValue({ data: roleEmployee, etag: '"role-v1"' })
    const view = await open(); await click(view, '设置岗位')
    expect(view.text()).toContain('车间按角色自动对应')
    expect(view.find('[aria-label="编辑车间"]').exists()).toBe(false)
    const field = view.findAllComponents(Field).find(item => item.props('label') === '岗位')!
    await field.find('input').setValue('金工操作工'); await click(view, '保存')
    expect(mocks.update).toHaveBeenCalledWith('worker-1', { workshop: 'metal', position: '金工操作工', is_supervisor: false }, '"role-v1"')
  })
  it('旧版本失败保留输入，要求重新读取且不能自动重试', async () => {
    mocks.update.mockRejectedValue({ isAxiosError: true, response: { status: 412, data: { error: { message: '记录已变化' } } } })
    const view = await open(); await click(view, '编辑')
    const input = view.findAllComponents(Field).find(item => item.props('label') === '岗位')!.find('input')
    await input.setValue('组长'); await click(view, '保存')
    expect(input.element.value).toBe('组长')
    expect(view.text()).toContain('重新读取')
    expect(mocks.update).toHaveBeenCalledTimes(1)
    expect(mocks.success).not.toHaveBeenCalled()
    expect(mocks.list).toHaveBeenCalledTimes(1)
    mocks.detail.mockResolvedValue({ data: { ...employee, position: '新岗位' }, etag: '"v4"' })
    await click(view, '重新读取当前配置')
    expect(input.element.value).toBe('新岗位')
    mocks.update.mockResolvedValue({ data: employee, etag: '"v5"' })
    await click(view, '保存')
    expect(mocks.update).toHaveBeenLastCalledWith('worker-1', expect.objectContaining({ position: '新岗位' }), '"v4"')
  })
  it('只允许选有效修改车间，空岗位不提交，读取后失去修改权不能打开编辑', async () => {
    mocks.options.mockResolvedValue({ workshops: [workshop, { id: 'sewing', name: '车缝车间', status: 'ACTIVE' }], editable_workshops: [workshop, { id: 'inactive', name: '停用车间', status: 'INACTIVE' }] })
    const view = await open(); await click(view, '编辑')
    expect(view.get('[aria-label="编辑车间"]').findAll('option').map(item => item.attributes('value'))).toEqual(['', 'metal'])
    await view.findAllComponents(Field).find(item => item.props('label') === '岗位')!.find('input').setValue('  ')
    await click(view, '保存')
    expect(mocks.update).not.toHaveBeenCalled()
    expect(view.text()).toContain('请输入岗位')
    await click(view, '取消')
    mocks.detail.mockResolvedValue({ data: { ...employee, can_edit: false }, etag: '"v2"' })
    await click(view, '编辑')
    expect(view.text()).toContain('不在可修改范围')
    expect(mocks.update).not.toHaveBeenCalled()
  })
  it('移除只从名单去掉，取消时不提交，也不改员工档案', async () => {
    const view = await open()
    mocks.confirm.mockRejectedValueOnce('cancel')
    await click(view, '移除')
    expect(mocks.roster).not.toHaveBeenCalled()
    expect(mocks.success).not.toHaveBeenCalled()
    await click(view, '移除')
    expect(mocks.confirm).toHaveBeenLastCalledWith(expect.objectContaining({ message: expect.stringContaining('以前的报工都不变') }))
    expect(mocks.roster).toHaveBeenCalledWith('worker-1', true)
    expect(mocks.update).not.toHaveBeenCalled()
    expect(mocks.list).toHaveBeenCalledTimes(2)
  })
  it('已移除的人单独一栏，只能恢复', async () => {
    const view = await open()
    mocks.list.mockResolvedValue({ data: [{ ...employee, roster_hidden: true }], meta: { page: 1, total: 1, total_pages: 1 } })
    await click(view, '已移除')
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, position_state: 'ROLE_ALL', roster: 'REMOVED' }), expect.any(AbortSignal))
    expect(view.findAll('button').some(item => ['编辑', '移除', '批量设置'].includes(item.text()))).toBe(false)
    await click(view, '恢复')
    expect(mocks.confirm).not.toHaveBeenCalled()
    expect(mocks.roster).toHaveBeenCalledWith('worker-1', false)
    expect(mocks.success).toHaveBeenCalledWith('已恢复')
  })
  it('以前标为已离岗的人可恢复任职', async () => {
    mocks.list.mockResolvedValue({ data: [{ ...employee, status: 'LEFT' }], meta: { page: 1, total: 1, total_pages: 1 } })
    const view = await open()
    await click(view, '恢复任职')
    expect(mocks.update).toHaveBeenCalledWith('worker-1', { status: 'ACTIVE' }, '"v1"')
  })
  it('直接填姓名添加，出错时保留输入，成功后回到车间员工', async () => {
    const view = await open()
    await click(view, '添加员工')
    expect(view.text()).toContain('给不用企业微信的人用')
    expect(view.find('[aria-label="添加到车间"]').exists()).toBe(false)
    await click(view, '确认添加')
    expect(view.text()).toContain('请填写姓名')
    const name = view.get('input[placeholder="填写姓名"]')
    await name.setValue(' 临时工甲 ')
    mocks.add.mockRejectedValueOnce(new Error('已经在本车间名单里'))
    await click(view, '确认添加')
    expect(view.text()).toContain('已经在本车间名单里')
    expect((name.element as HTMLInputElement).value).toBe(' 临时工甲 ')
    await click(view, '确认添加')
    expect(mocks.add).toHaveBeenLastCalledWith('metal', '临时工甲')
    expect(mocks.success).toHaveBeenCalledWith('已添加临时工甲')
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, position_state: 'ROLE_ALL', roster: 'SHOWN' }), expect.any(AbortSignal))
  })
  it('有多个车间时要先选添加到哪个车间', async () => {
    const both = [workshop, { id: 'sewing', name: '车缝车间', status: 'ACTIVE' }]
    mocks.options.mockResolvedValue({ workshops: both, editable_workshops: both })
    const view = await open()
    await click(view, '添加员工')
    await view.get('input[placeholder="填写姓名"]').setValue('临时工甲')
    await click(view, '确认添加')
    expect(view.text()).toContain('请选择车间。')
    await view.get('[aria-label="添加到车间"]').setValue('sewing')
    await click(view, '确认添加')
    expect(mocks.add).toHaveBeenCalledWith('sewing', '临时工甲')
  })
  it('手工添加的人显示来源，编辑时不能换车间', async () => {
    const local = { ...employee, is_local: true, roles: '未分配', department: '未分配' }
    mocks.list.mockResolvedValue({ data: [local], meta: { page: 1, total: 1, total_pages: 1 } })
    mocks.detail.mockResolvedValue({ data: local, etag: '"v1"' })
    const view = await open()
    expect(view.text()).toContain('本车间添加')
    expect(view.text()).not.toContain('角色：')
    await click(view, '编辑')
    expect(view.find('[aria-label="编辑车间"]').exists()).toBe(false)
  })
  it('搜索重置分页，车间选择只传筛选不扩展名单', async () => {
    mocks.options.mockResolvedValue({ workshops: [workshop, { id: 'sewing', name: '车缝车间', status: 'ACTIVE' }], editable_workshops: [workshop] })
    mocks.list.mockResolvedValue({ data: [employee], meta: { page: 1, total: 21, total_pages: 2 } })
    const view = await open(); await click(view, '下一页')
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }), expect.any(AbortSignal))
    await view.get('[aria-label="搜索员工"] input').setValue('  甲  '); await click(view, '搜索')
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, q: '甲', position_state: 'ROLE_PENDING' }), expect.any(AbortSignal))
    await view.get('[aria-label="筛选车间"]').setValue('sewing'); await flushPromises()
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, workshop: 'sewing', position_state: 'ROLE_PENDING' }), expect.any(AbortSignal))
  })
  it('默认打开待设置岗位，切换车间员工时去掉岗位筛选', async () => {
    const view = await open()
    await click(view, '车间员工')
    expect(mocks.list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, position_state: 'ROLE_ALL' }), expect.any(AbortSignal))
    expect(view.text()).toContain('车间员工')
  })
  it('列表错误可重试，保存失败不关闭编辑器，页面离开后不消费旧结果', async () => {
    mocks.list.mockRejectedValueOnce(new Error('名单读取失败'))
    const view = await open(); expect(view.text()).toContain('名单读取失败')
    await click(view, '重试'); await click(view, '编辑')
    mocks.update.mockRejectedValueOnce(new Error('保存失败'))
    await click(view, '保存'); expect(view.text()).toContain('保存失败')
    expect(mocks.success).not.toHaveBeenCalled()
    let resolve!: (value: unknown) => void
    mocks.update.mockReturnValue(new Promise(done => { resolve = done }))
    await click(view, '保存')
    view.unmount(); wrapper = undefined
    resolve({ data: employee, etag: '"v3"' }); await flushPromises()
    expect(mocks.success).not.toHaveBeenCalled()
  })
})
