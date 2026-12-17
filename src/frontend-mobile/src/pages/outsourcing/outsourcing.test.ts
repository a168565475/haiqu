import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import OutsourcingPrintingPage from './printing.vue'
import OutsourcingSewingPage from './sewing.vue'
import { List as VanList } from 'vant'
import OutsourcingDetailPage from './detail.vue'
import OutsourcingProgressCard from '@/components/OutsourcingProgressCard.vue'

const mocks = vi.hoisted(() => ({
  permission: vi.fn<(code: string) => boolean>(),
  fetchOrders: vi.fn(),
  fetchDetail: vi.fn(),
  fetchTargets: vi.fn(),
  submitPickup: vi.fn(),
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 1, display_name: '吴杰', username: 'wujie', is_superuser: false, employee: null, permissions: [] },
    generation: 1,
    hasPermission: mocks.permission,
  }),
}))

vi.mock('@/api/outsourcingMobile', () => ({
  fetchMobileOutsourcingOrders: mocks.fetchOrders,
  fetchMobileOutsourcingDetail: mocks.fetchDetail,
  fetchSewingPickupTargets: mocks.fetchTargets,
  submitProcessorPickup: mocks.submitPickup,
}))

let wrapper: VueWrapper | undefined

const samplePrintingRow = {
  id: 'order-print-1',
  row_key: 'TUBE:order-print-1',
  record_type: 'TUBE' as const,
  detail_access: 'TUBE' as const,
  order_number: 'OS-20261204-01',
  production_task_number: 'HT26210-5',
  status: 'PROCESSING',
  status_display: '加工中',
  is_plan: true,
  warehouse_actions: ['dispatch'],
  plan_summary: { transferred_quantity: '0', receivable_quantity: '100' },
  delivery_date: '2026-12-10',
  factory_names: ['宏达丝印厂'],
  product: { product_name: '空心椅', color_name: '湖蓝（7716C）' },
  dispatched_quantities: [{ quantity: '100', unit: '片' }],
  returned_quantities: [{ quantity: '0', unit: '片' }],
}

const sampleDetail = {
  id: 'order-print-1',
  order_number: 'OS-20261204-01',
  task_number: 'HT26210-5',
  status: 'PROCESSING',
  etag: '"print-v1"',
  is_plan: true,
  screen_print_pieces: true,
  permissions: {can_dispatch: true},
  craft_name: '丝印',
  schedule_product_id: 'sp-1',
  product_line_id: 'pl-1',
  product_name: '空心椅',
  product_number: '',
  color: '湖蓝（7716C）',
  quantity: '100',
  unit: '片',
  planned_dispatch_date: '2026-12-03',
  expected_return_date: '2026-12-10',
  remark: '',
  lines: [
    {
      id: 'line-1',
      component_identity: 'comp-backrest',
      part_name: '靠背裁片',
      factory_id: 'fac-print',
      factory_name: '宏达丝印厂',
      quantity: '100',
      unit: '片',
      dispatched_quantity: '100',
      transferred_quantity: '0',
      receivable_quantity: '100',
    },
  ],
}

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/outsourcing/printing', component: OutsourcingPrintingPage },
      { path: '/outsourcing/sewing', component: OutsourcingSewingPage },
      { path: '/outsourcing/detail', component: OutsourcingDetailPage },
    ],
  })
}

beforeEach(() => {
  vi.resetAllMocks()
  sessionStorage.clear()
  mocks.fetchOrders.mockResolvedValue({
    data: [samplePrintingRow],
    meta: { page: 1, total: 1, total_pages: 1 },
  })
  mocks.fetchDetail.mockResolvedValue(sampleDetail)
  mocks.fetchTargets.mockResolvedValue([
    {
      planId: 'sewing-plan-1',
      factoryId: 'factory-1',
      orderNumber: 'OS-20261204-09',
      etag: '"sew-v1"',
      sewingGroupId: null,
      craftId: 'craft-sewing',
      scheduleProductId: 'sp-1',
      factoryNames: ['锦绣车缝厂'],
      pieces: [
        {
          component_identity: 'comp-backrest',
          part_name: '靠背裁片',
          specification: '',
          unit: '片',
          max_quantity: '100',
          blockers: [],
          processor_source: {
            factory_id: 'fac-print',
            factory_name: '宏达丝印厂',
            order_id: 'order-print-1',
            order_number: 'OS-20261204-01',
            order_line_id: 'line-1',
            available_quantity: '100',
          },
        },
      ],
    },
  ])
  mocks.submitPickup.mockResolvedValue(sampleDetail)
})

afterEach(async () => {
  wrapper?.unmount()
  wrapper = undefined
  // Vant 的导航占位会在挂载后 100、200、300ms 再次测量。
  await new Promise(resolve => setTimeout(resolve, 310))
})

describe('丝印外发查看与登记拉货权限分离', () => {
  it('一片填写、一项留空时只合计已填数，全部填入后按单位显示并保留来源', async () => {
    const [target] = await mocks.fetchTargets()
    const firstPiece = target.pieces[0]
    mocks.fetchTargets.mockResolvedValue([{ ...target, pieces: [firstPiece, {
      ...firstPiece, component_identity: 'strap', part_name: '背带', max_quantity: '8', unit: '条',
      processor_source: { ...firstPiece.processor_source, factory_name: '二号丝印厂', order_line_id: 'line-2' },
    }] }])
    mocks.permission.mockReturnValue(true)
    const router = makeRouter()
    await router.push({path: '/outsourcing/detail', query: {id: 'order-print-1', craft: 'SCREEN_PRINTING', pickup: '1'}})
    wrapper = mount({template: '<router-view />'}, {attachTo: document.body, global: {plugins: [router]}})
    await flushPromises()

    const dialog = document.body.querySelector<HTMLElement>('[role="dialog"][aria-label="登记拉货"]')!
    const first = dialog.querySelector<HTMLInputElement>('[aria-label="靠背裁片本次拉走数量"]')!
    const second = dialog.querySelector<HTMLInputElement>('[aria-label="背带本次拉走数量"]')!
    first.value = '40'
    first.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(second.value).toBe('')
    expect(dialog.querySelector('.footer-total strong')?.textContent).toBe('40 片')
    expect(second.closest('article')?.textContent).toContain('二号丝印厂')

    dialog.querySelector<HTMLButtonElement>('.piece-section-heading button')!.click()
    await flushPromises()
    expect(second.value).toBe('8')
    expect(dialog.querySelector('.footer-total strong')?.textContent).toBe('100 片、8 条')
    expect(mocks.submitPickup).not.toHaveBeenCalled()
  })

  it('仅具备查看权限时可查看任务单进度，但不显示「登记拉货」按钮', async () => {
    mocks.permission.mockImplementation(code => code === 'outsourcing.view_outsourcingorder')
    const router = makeRouter()
    await router.push('/outsourcing/printing')
    wrapper = mount({ template: '<router-view />' }, { global: { plugins: [router] } })
    await flushPromises()

    expect(wrapper.text()).toContain('HT26210-5')
    expect(wrapper.text()).toContain('宏达丝印厂')
    expect(wrapper.text()).toContain('空心椅 · 湖蓝（7716C）')
    expect(wrapper.text()).not.toContain('登记拉货')

    await router.push({ path: '/outsourcing/detail', query: { id: 'order-print-1', craft: 'SCREEN_PRINTING' } })
    await flushPromises()
    expect(wrapper.text()).toContain('靠背裁片')
    expect(wrapper.text()).toContain('待交 100')
    expect(wrapper.text()).not.toContain('登记拉货')
  })

  it('同时具备交接权限时显示「登记拉货」，支持填入实拉片数并提交直交记账', async () => {
    const perms = new Set([
      'outsourcing.view_outsourcingorder',
      'outsourcing.confirm_dispatch_outsourcingorder',
    ])
    mocks.permission.mockImplementation(code => perms.has(code))
    const router = makeRouter()
    await router.push('/outsourcing/printing')
    wrapper = mount({ template: '<router-view />' }, { attachTo: document.body, global: { plugins: [router] } })
    await flushPromises()

    const pickupBtn = wrapper.get('.pickup-entry-btn')
    expect(pickupBtn.text()).toBe('登记拉货')
    await pickupBtn.trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/outsourcing/detail')
    expect(mocks.fetchTargets).toHaveBeenCalledTimes(1)

    const input = document.body.querySelector<HTMLInputElement>('input[aria-label="靠背裁片本次拉走数量"]')!
    expect(input).not.toBeNull()
    input.value = '60'
    input.dispatchEvent(new Event('input'))
    await flushPromises()

    const confirmBtn = [...document.body.querySelectorAll('button')].find(b => b.textContent?.includes('确认登记'))!
    confirmBtn.click()
    await flushPromises()

    expect(mocks.submitPickup).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [{ component_identity: 'comp-backrest', quantity: '60', print_order_line_id: 'line-1' }],
      }),
    )
  })

  it('同一颜色按接收厂和单号选去向，取消或重选原去向保留已填数量', async () => {
    const [first] = await mocks.fetchTargets()
    const second = {...first, factoryId: 'factory-2', factoryNames: ['东升车缝厂'], orderNumber: 'WF-2',
      pieces: [{...first.pieces[0], part_name: '椅面裁片', component_identity: 'seat', max_quantity: '9'}]}
    mocks.fetchTargets.mockResolvedValue([first, second, {...second, planId: 'sewing-plan-3', orderNumber: 'WF-3'}])
    mocks.permission.mockReturnValue(true)
    const router = makeRouter()
    await router.push({path: '/outsourcing/detail', query: {id: 'order-print-1', craft: 'SCREEN_PRINTING', pickup: '1'}})
    wrapper = mount({template: '<router-view />'}, {attachTo: document.body, global: {plugins: [router]}})
    await flushPromises()
    const dialog = document.body.querySelector<HTMLElement>('.drawer-shell[role="dialog"]')!
    expect(dialog.querySelector<HTMLInputElement>('.piece-input-wrap input')).toBeNull()
    expect(dialog.querySelector<HTMLButtonElement>('.drawer-footer button')!.disabled).toBe(true)
    const destination = dialog.querySelector<HTMLButtonElement>('[role="combobox"][aria-label="接收加工厂和车缝单"]')!
    destination.click()
    await flushPromises()
    const options = [...document.querySelectorAll<HTMLElement>('[role="option"]')]
    expect(options[1]?.textContent).toContain('东升车缝厂')
    expect(options[1]?.textContent).toContain('WF-2')
    expect(options[2]?.textContent).toContain('东升车缝厂')
    expect(options[2]?.textContent).toContain('WF-3')
    options[1]!.click()
    await flushPromises()
    expect(dialog.textContent).toContain('椅面裁片')
    expect(dialog.textContent).not.toContain('靠背裁片')
    const input = dialog.querySelector<HTMLInputElement>('.piece-input-wrap input')!
    input.value = '10'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(dialog.textContent).toContain('本次最多可拉 9 片')
    destination.click()
    await flushPromises()
    document.querySelector<HTMLElement>('[role="option"][aria-selected="true"]')!.click()
    await flushPromises()
    expect(input.value).toBe('10')
    destination.click()
    await flushPromises()
    destination.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(destination.getAttribute('aria-expanded')).toBe('false')
    expect(dialog.querySelector<HTMLInputElement>('.piece-input-wrap input')!.value).toBe('10')
    destination.click()
    await flushPromises()
    dialog.querySelectorAll<HTMLElement>('[role="option"]')[2]!.click()
    await flushPromises()
    expect(dialog.querySelector('.target-code')!.textContent).toContain('WF-3')
    expect(dialog.querySelector<HTMLInputElement>('.piece-input-wrap input')!.value).toBe('')
    expect(mocks.submitPickup).not.toHaveBeenCalled()
  })

  it('弱网后重开抽屉，沿用原登记编号和数量重试，不重复建单', async () => {
    mocks.permission.mockReturnValue(true)
    mocks.submitPickup.mockRejectedValueOnce(new Error('连接中断'))
    const router = makeRouter()
    await router.push({path: '/outsourcing/detail', query: {id: 'order-print-1', craft: 'SCREEN_PRINTING', pickup: '1'}})
    wrapper = mount({template: '<router-view />'}, {attachTo: document.body, global: {plugins: [router]}})
    await flushPromises()
    const input = document.body.querySelector<HTMLInputElement>('input[aria-label="靠背裁片本次拉走数量"]')!
    input.value = '60'
    input.dispatchEvent(new Event('input'))
    const confirm = () => document.body.querySelector<HTMLButtonElement>('.drawer-footer button')!.click()
    confirm()
    await flushPromises()
    expect(input.disabled).toBe(true)
    const firstAttempt = mocks.submitPickup.mock.calls[0][0]
    expect(firstAttempt.clientRequestId).toBeTruthy()
    wrapper.unmount()
    wrapper = mount({template: '<router-view />'}, {attachTo: document.body, global: {plugins: [router]}})
    await flushPromises()
    expect(document.body.textContent).toContain('核对并重试原登记')
    confirm()
    await flushPromises()
    expect(mocks.submitPickup.mock.calls[1][0]).toEqual(firstAttempt)
    expect(sessionStorage.getItem('printing-pickup:1:order-print-1')).toBeNull()
  })

  it('筛选折叠后保留工厂与搜索条件，四个状态可通过键盘切换', async () => {
    mocks.permission.mockReturnValue(true)
    mocks.fetchOrders.mockResolvedValue({
      data: [samplePrintingRow],
      meta: {page: 1, total: 1, total_pages: 1},
      options: {dualAccess: true, warehouseMode: true, factories: [{id: 'print', name: '宏达丝印厂'}]},
    })
    const router = makeRouter()
    await router.push('/outsourcing/printing')
    wrapper = mount({template: '<router-view />'}, {global: {plugins: [router]}})
    await flushPromises()
    const toggle = wrapper.get('button[aria-label="筛选查看范围和加工厂"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    await wrapper.findAll('select')[1].setValue('print')
    await flushPromises()
    await toggle.trigger('click')
    await wrapper.get('input[type="search"]').setValue('HT26210-5')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper.get('[role="tab"][aria-selected="true"]').trigger('keydown.right')
    await flushPromises()
    expect(mocks.fetchOrders).toHaveBeenLastCalledWith(expect.objectContaining({
      status: 'PROCESSING', search: 'HT26210-5', warehouse: true, factoryId: 'print',
    }))
  })

  it('单色卡片按百分比填充胶囊，区分小数、缺失进度和无需外发', async () => {
    const row = {...samplePrintingRow, plan_summary: {dispatch_progress: '0.3', receipt_progress: 125}}
    const card = mount(OutsourcingProgressCard, {props: {row, sewing: false, canPickup: false}})
    wrapper = card
    const bars = card.findAll('[role="progressbar"]')
    expect(bars.map(bar => bar.attributes('aria-label'))).toEqual(['外发进度', '入库进度'])
    expect(bars.map(bar => bar.text())).toEqual(['0.3%', '100%'])
    expect(bars.map(bar => (bar.element as HTMLElement).style.getPropertyValue('--progress'))).toEqual(['0.3%', '100%'])
    await card.setProps({row: {...row, dispatch_required: false, plan_summary: {receipt_progress: ' '}}})
    expect(card.findAll('dd').map(item => item.text())).toEqual(['无需外发', '—'])
    expect(card.find('[role="progressbar"]').exists()).toBe(false)
    await card.setProps({row: {...row, is_plan: false}})
    expect(card.findAll('dd').map(item => item.text())).toEqual(['—', '—'])
  })

  it('丝印合单显示整单双进度，展开可看分色待交，登记拉货直接打开还有货的颜色', async () => {
    mocks.permission.mockReturnValue(true)
    const member = (id: string, color: string, pending: number) => ({
      id, product_name: '空心椅', product_color_display: color,
      dispatched_quantities: [{quantity: '15', unit: '片'}],
      receivable_quantities: [{quantity: String(pending), unit: '片'}],
    })
    const group = {...samplePrintingRow, sewing_group_id: 'print-root', warehouseMode: true,
      plan_summary: {dispatch_progress: 100, receipt_progress: '60.36', quantity_totals: [{unit: '片', receivable_quantity: '12'}]},
      sewing_products: [member('order-print-1', '卡其', 0), member('print-blue', '湖蓝', 12)]}
    mocks.fetchOrders.mockResolvedValue({data: [group], meta:{page:1,total:1,total_pages:1}})
    const router = makeRouter()
    await router.push('/outsourcing/printing')
    wrapper = mount({template: '<router-view />'}, {global: {plugins: [router]}})
    await flushPromises()
    const card = wrapper.get('article')
    expect(card.findAll('[role="progressbar"]').map(bar => bar.text())).toEqual(['100%', '60.4%'])
    expect(card.text()).toContain('卡其、湖蓝')
    expect(card.text()).not.toContain('15 片')
    expect(card.get('details').text()).toMatch(/卡其待交0 片.*湖蓝待交12 片/)
    await wrapper.findAll('button').find(button => button.text().includes('登记拉货'))!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({id: 'print-blue', pickup: '1'})
  })

  it('车缝合单保留分色计划，裁片和部位单位不同仍显示整单双进度，返回只更新变动行', async () => {
    mocks.permission.mockReturnValue(true)
    const makeRow = (id: string, number: string) => ({...samplePrintingRow,
      id, row_key: 'TUBE:' + id, order_number: number, warehouseMode: true})
    const top = makeRow('unchanged', '首批单')
    const unrelated = makeRow('other', '另一张单')
    const quantity = (value: number, unit: string) => ({quantity: String(value), unit})
    const group = {...makeRow('representative', '合单'), sewing_group_id: 'root',
      plan_summary: {dispatch_progress: 50, receipt_progress: 0}, sewing_products: [
      {id: 'red', product_name: '折叠椅', product_color_display: '红', planned_quantities: [quantity(10, '套')],
        dispatched_quantities: [quantity(8, '片'), quantity(3, '件')], returned_quantities: [quantity(4, '套')]},
      {id: 'blue', product_name: '折叠椅', product_color_display: '蓝', planned_quantities: [quantity(20, '套')],
        dispatched_quantities: [quantity(3, '片')], returned_quantities: [quantity(0, '套')]},
    ]}
    let latest = false
    let removed = false
    mocks.fetchOrders.mockImplementation(({page}) => Promise.resolve({
      data: page === 1 ? [top] : removed ? [unrelated] : [latest ? {...group, order_number: '更新后的合单',
        plan_summary: {dispatch_progress: 75, receipt_progress: 25}} : group,
        latest ? {...unrelated, order_number: '原页其他行不应被覆盖'} : unrelated],
      meta: {page, total: 3, total_pages: 2},
    }))
    const router = makeRouter()
    await router.push('/outsourcing/sewing')
    wrapper = mount({template: '<router-view v-slot="{ Component }"><keep-alive><component :is="Component" /></keep-alive></router-view>'},
      {global: {plugins: [router]}})
    await flushPromises()
    wrapper.getComponent(VanList).vm.$emit('load')
    await flushPromises()
    const groupCard = wrapper.findAll('article').find(card => card.text().includes('合单'))!
    expect(groupCard.findAll('[role="progressbar"]').map(bar => bar.attributes('aria-valuenow'))).toEqual(['50', '0'])
    expect(groupCard.text()).toContain('红、蓝')
    expect(groupCard.text()).not.toMatch(/8 片|3 件|4 套|裁片已发|车缝已回/)
    expect(groupCard.get('details').text()).toMatch(/红计划10 套.*蓝计划20 套/)
    await groupCard.get('.receipts-link').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ id: 'representative', focus: 'receipts' })
    await router.push('/')
    latest = true
    window.dispatchEvent(new CustomEvent('mobile-outsourcing-updated', {detail: {printId: 'print', sewingId: 'blue', sewingGroupId: 'root'}}))
    await router.push('/outsourcing/sewing')
    await flushPromises()
    expect(mocks.fetchOrders.mock.calls.map(call => call[0].page)).toEqual([1, 2, 2])
    expect(wrapper.text()).toContain('首批单')
    expect(wrapper.text()).toContain('另一张单')
    expect(wrapper.text()).toContain('更新后的合单')
    expect(wrapper.findAll('[role="progressbar"]').map(bar => bar.text())).toEqual(['75%', '25%'])
    expect(wrapper.text()).not.toContain('原页其他行不应被覆盖')
    await router.push('/')
    removed = true
    window.dispatchEvent(new CustomEvent('mobile-outsourcing-updated', {detail: {printId: 'print', sewingId: 'blue', sewingGroupId: 'root'}}))
    await router.push('/outsourcing/sewing')
    await flushPromises()
    expect(wrapper.text()).not.toContain('更新后的合单')
    expect(wrapper.text()).toContain('另一张单')
    expect(wrapper.text()).toContain('首批单')
  })

})
