import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as assistantApi from '@/api/assistant';
import { fetchPurchaseOrderOptions } from '@/api/purchaseOrders';
import * as api from '@/api/taskOrders';
import type { TaskOrderPage } from '@/types/taskOrder';
import { lastPurchase, lineFixture, pageFixture } from './spec-support';
import TaskOrderView from './index.vue';

const auth = vi.hoisted(() => ({ denied: new Set<string>() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    user: { id: 1, is_superuser: false },
    hasPermission: (code: string) => !auth.denied.has(code),
    moduleCan: (code: string) => !auth.denied.has(code)
  })
}));
vi.mock('@/api/taskOrders');
vi.mock('@/api/assistant');
vi.mock('@/api/purchaseOrders', () => ({
  fetchPurchaseOrderOptions: vi.fn(),
  downloadSupplierPurchaseSheetXlsx: vi.fn()
}));

const names = [
  'purchase-orders',
  'purchase-order-detail',
  'supplier-purchase-sheets',
  'supplier-purchase-sheet-editor',
  'bom-edit',
  'bom-preview'
];
let wrapper: VueWrapper;
let router: Router;

const respond = (data: TaskOrderPage, etag = 'v1') => ({ data, etag });
const httpError = (status: number, message = '') => ({ response: { status, data: { error: { message } } } });

async function open(data = pageFixture(), url = '/purchase-orders/tasks/task-1') {
  vi.mocked(api.openTaskOrder).mockResolvedValue(respond(data));
  vi.mocked(api.fetchTaskOrder).mockResolvedValue(respond(data));
  const blank = { render: () => null };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/purchase-orders/tasks/:taskId', name: 'purchase-task-order', component: blank },
      ...names.map(name => ({ path: `/${name}/:id?/:bomId?`, name, component: blank }))
    ]
  });
  await router.push(url);
  wrapper = mount(TaskOrderView, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}

const button = (text: string) => {
  const found = [...document.querySelectorAll('button')].filter(item => item.textContent?.trim() === text).at(-1);
  if (!found) throw new Error(`没有找到按钮：${text}`);
  return found;
};
async function click(text: string) {
  button(text).click();
  await flushPromises();
}
const dialog = () => document.querySelector('.app-window-dialog')?.textContent ?? '';
const rows = () => wrapper.findAll('[data-testid="pending-lines"] .el-table__body tbody tr');
const input = (row: number, testId: string) => rows()[row].get<HTMLInputElement>(`[data-testid="${testId}"] input`);
const statuses = () => rows().map(row => row.get('.line-status').text());
const summary = () => wrapper.get('[data-testid="order-summary"]').text().replaceAll(/\s+/g, '');
const complete = (number: number) =>
  lineFixture(number, {
    terms: {
      supplier_id: 'supplier-1',
      delivery_date: '2099-01-05',
      actual_purchase_quantity: '100',
      unit_price: '0.5'
    }
  });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
  auth.denied.clear();
  Element.prototype.scrollIntoView = vi.fn();
  vi.mocked(fetchPurchaseOrderOptions).mockResolvedValue({
    production_tasks: [],
    suppliers: [
      { id: 'supplier-1', supplier_number: 'S1', supplier_name: '甲五金厂', supplier_categories: ['HARDWARE'] },
      { id: 'supplier-2', supplier_number: 'S2', supplier_name: '乙五金厂', supplier_categories: ['HARDWARE'] }
    ],
    currencies: [],
    default_currency_id: 'cny'
  });
});
afterEach(() => {
  wrapper.unmount();
  ElMessage.closeAll();
  document.body.innerHTML = '';
});

describe('打开采购单', () => {
  it('带出上次的供应商和单价，数量默认是还没买的量，没买过的写明要自己选', async () => {
    await open();
    expect(api.openTaskOrder).toHaveBeenCalledExactlyOnceWith('task-1');
    expect(rows()[0].text()).toContain('甲五金厂');
    expect(rows()[0].text()).toContain('带出的是 12-03 那次的');
    expect(input(0, 'purchase-line-unit-price').element.value).toBe('0.03');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('100');
    expect(rows()[1].text()).toContain('没买过，要自己选');
    expect(statuses()).toEqual(['还差 交期', '还差 供应商、单价、交期']);
    expect(wrapper.text()).toContain('折叠椅 1,200 把');
  });

  it('同品名不同规格时说清楚，不冒充同一个料', async () => {
    await open(
      pageFixture({ lines: [lineFixture(1, { last_purchase: { ...lastPurchase, same_specification: false } })] })
    );
    expect(rows()[0].text()).toContain('同品名 12-03 买过，请核对单价');
  });

  it('存过的内容按存的来，不再用上次的盖掉', async () => {
    await open(
      pageFixture({
        lines: [
          lineFixture(1, { last_purchase: lastPurchase, terms: { supplier_id: 'supplier-2', unit_price: '0.05' } })
        ]
      })
    );
    expect(rows()[0].text()).toContain('乙五金厂');
    expect(rows()[0].text()).not.toContain('带出的是');
    expect(input(0, 'purchase-line-unit-price').element.value).toBe('0.05');
  });

  it('有问题的行、不买的行、BOM 在改的行各归各处，不混在待下单里', async () => {
    await open(
      pageFixture({
        lines: [
          complete(1),
          lineFixture(2, { skip_reason: 'IN_STOCK' }),
          lineFixture(3, { blocked_reason: '折叠椅：BOM 还没确认' }),
          lineFixture(4, { is_ordered: true })
        ],
        problem_lines: [
          {
            bom_id: 'bom-1',
            bom_line_id: 'bad-1',
            section_title: '塑料类',
            line_number: 3,
            name: '杯圈',
            product_name: '折叠椅',
            reason: '没填用量'
          }
        ]
      })
    );
    expect(rows()).toHaveLength(1);
    const problems = wrapper.get('[data-testid="problem-lines"]').text();
    for (const text of ['杯圈', '没填用量', '螺丝3', '折叠椅：BOM 还没确认']) expect(problems).toContain(text);
    expect(wrapper.get('[data-testid="problem-lines"] a').attributes('href')).toContain('line=bad-1');
    expect(wrapper.get('[data-testid="skipped-lines"]').text()).toContain('有库存');
  });

  it('只有查看权限时只读，不会顺手建采购单', async () => {
    auth.denied.add('procurement.add_purchaseorder');
    await open();
    expect(api.openTaskOrder).not.toHaveBeenCalled();
    expect(api.fetchTaskOrder).toHaveBeenCalledExactlyOnceWith('task-1');
    expect(wrapper.find('.card-foot').exists()).toBe(false);
    expect(input(0, 'purchase-line-quantity').element.disabled).toBe(true);
  });

  it('打不开时说明原因，可以重试', async () => {
    vi.mocked(api.openTaskOrder).mockRejectedValueOnce(httpError(409, '这张任务单还没有确认过的 BOM，不能下采购单。'));
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture()));
    await open();
    wrapper.unmount();
    vi.mocked(api.openTaskOrder).mockReset();
    vi.mocked(api.openTaskOrder).mockRejectedValueOnce(httpError(409, '这张任务单还没有确认过的 BOM，不能下采购单。'));
    wrapper = mount(TaskOrderView, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain('还没有确认过的 BOM');
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture()));
    await click('重新读取');
    expect(rows()).toHaveLength(2);
  });
});

describe('填写和保存', () => {
  it('没填全也能保存，只交填了的内容', async () => {
    await open();
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture(), 'v2'));
    await input(1, 'purchase-line-unit-price').setValue('1.5');
    await click('保存');
    const [taskId, lines, etag] = vi.mocked(api.saveTaskOrder).mock.calls[0];
    expect([taskId, etag]).toEqual(['task-1', 'v1']);
    expect(lines[1]).toMatchObject({ id: 'line-2', supplier_id: null, unit_price: '1.5', delivery_date: null });
  });

  it('数量填错格式时不保存，说明是哪个料', async () => {
    await open();
    await input(0, 'purchase-line-quantity').setValue('一百');
    await click('保存');
    expect(api.saveTaskOrder).not.toHaveBeenCalled();
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('「螺丝1」数量要大于 0');
  });

  it('别人改过这张单时读最新的，正在填的内容留着', async () => {
    await open();
    await input(1, 'purchase-line-unit-price').setValue('1.5');
    vi.mocked(api.saveTaskOrder).mockRejectedValueOnce(httpError(412));
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture(), 'v9'));
    await click('保存');
    expect(input(1, 'purchase-line-unit-price').element.value).toBe('1.5');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('你填的还在');
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture(), 'v10'));
    await click('保存');
    expect(vi.mocked(api.saveTaskOrder).mock.lastCall![2]).toBe('v9');
  });

  it('这行不买要选原因，可以撤销', async () => {
    await open();
    const skipped = pageFixture({ lines: [lineFixture(1, { skip_reason: 'BOUGHT_OFFLINE' }), lineFixture(2)] });
    vi.mocked(api.skipTaskOrderLine).mockResolvedValue(respond(skipped, 'v2'));
    await rows()[0].findAll('button').at(-1)!.trigger('click');
    [...document.querySelectorAll<HTMLElement>('.el-radio')]
      .find(item => item.textContent?.includes('线下已买'))!
      .click();
    await click('确定不买');
    expect(api.skipTaskOrderLine).toHaveBeenLastCalledWith(
      'task-1',
      { line_id: 'line-1', reason: 'BOUGHT_OFFLINE' },
      'v1'
    );
    expect(rows()).toHaveLength(1);
    await click('撤销');
    expect(api.skipTaskOrderLine).toHaveBeenLastCalledWith('task-1', { line_id: 'line-1', reason: '' }, 'v2');
  });
});

describe('下单', () => {
  const twoLines = () => pageFixture({ lines: [complete(1), lineFixture(2)] });
  const placed = () =>
    pageFixture({
      lines: [lineFixture(1, { is_ordered: true }), lineFixture(2)],
      suppliers: [
        {
          purchase_order_id: 'order-1',
          order_number: 'CGDD-1',
          supplier_id: 'supplier-1',
          supplier_name: '甲五金厂',
          line_count: 1,
          total_amount: '50.0000',
          ordered_at: '2026-12-25T10:00:00+08:00',
          delivery_date: '2099-01-05',
          waiting_line_count: 1,
          sheet_id: 'sheet-1',
          sheet_status: 'PUBLISHED'
        }
      ],
      placed_order_id: 'order-1'
    });

  it('一行都没填全时不弹窗，直接说差什么', async () => {
    await open();
    await click('下单');
    expect(dialog()).toBe('');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('供应商、数量、单价、交期');
  });

  it('弹窗按供应商列行数和金额，确认后只下填全的行，停在已下单', async () => {
    await open(twoLines());
    expect(summary()).toBe('可以下单1行，合计¥50.00；还有1行没填全，会留在待下单');
    await click('下单');
    expect(dialog()).toContain('下单给 1 家供应商');
    expect(dialog()).toContain('¥50.00');
    expect(document.querySelector('[data-testid="place-rest"]')!.textContent).toContain(
      '还有 1 行没填全，留在待下单：螺丝2'
    );
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('确认下单');
    expect(api.placeTaskOrder).toHaveBeenCalledExactlyOnceWith(
      'task-1',
      expect.objectContaining({ line_ids: ['line-1'], currency_id: 'cny', publish: true }),
      'v1'
    );
    const suppliers = wrapper.get('[data-testid="ordered-suppliers"]').text();
    expect(suppliers).toContain('还有 1 行没到');
    expect(suppliers).toContain('导出');
    expect(rows()).toHaveLength(1);
  });

  it('先看采购表再下单：只生成草稿，直接打开那张采购表', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('先看采购表再下单');
    expect(vi.mocked(api.placeTaskOrder).mock.calls[0][1].publish).toBe(false);
    expect(router.currentRoute.value).toMatchObject({
      name: 'supplier-purchase-sheet-editor',
      params: { id: 'sheet-1' }
    });
  });

  it('没收到结果时只能原样再试，用同一个请求号', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockRejectedValueOnce(new Error('网络中断'));
    await click('确认下单');
    expect(dialog()).toContain('可能已经下成功');
    expect(() => button('取消')).toThrow();
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('再试一次');
    const [first, second] = vi.mocked(api.placeTaskOrder).mock.calls;
    expect(second[1]).toEqual(first[1]);
  });

  it('BOM 刚改过时关掉弹窗、读最新内容，请他核对', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockRejectedValueOnce(
      httpError(409, 'BOM 刚刚改过，待下单的行有变化，请刷新后核对再下单。')
    );
    vi.mocked(api.openTaskOrder).mockResolvedValue(
      respond(
        pageFixture({
          lines: [lineFixture(1, { required_quantity: '120.0000', remaining_purchase_quantity: '120.0000' })]
        }),
        'v5'
      )
    );
    await click('确认下单');
    expect(dialog()).toBe('');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('120');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('BOM 刚刚改过');
  });

  it('没有下单权限时只能保存', async () => {
    auth.denied.add('procurement.submit_purchaseorder');
    await open(twoLines());
    expect(() => button('下单')).toThrow();
    expect(button('保存')).toBeTruthy();
  });

  it('买够的料可以再买一些，数量空着自己填', async () => {
    await open(pageFixture({ lines: [lineFixture(1, { is_ordered: true, last_purchase: lastPurchase })] }));
    expect(rows()).toHaveLength(0);
    await click('再买一些');
    document.querySelector<HTMLElement>('.buy-more input')!.click();
    await flushPromises();
    await click('放到待下单');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('');
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture()));
    await click('保存');
    expect(vi.mocked(api.saveTaskOrder).mock.calls[0][1][0]).toMatchObject({ id: 'line-1', extra: true });
  });
});

describe('不在系统里下单', () => {
  it('标过的单只读，可以撤销', async () => {
    await open(pageFixture({ closed: 'OFFLINE' }));
    expect(wrapper.find('.card-foot').exists()).toBe(false);
    vi.mocked(api.setTaskOffline).mockResolvedValue(respond(pageFixture(), 'v2'));
    await click('撤销，改回在系统里下单');
    expect(api.setTaskOffline).toHaveBeenCalledExactlyOnceWith('task-1', false);
    expect(button('下单')).toBeTruthy();
  });
});

describe('智能体备好的内容', () => {
  const draft = (changes = {}) => ({
    id: 'd1',
    form: 'PURCHASE' as const,
    task_number: 'RW-2601',
    path: '',
    lines: [{ key: 'bom-line-2', name: '螺丝2', unit: '个', quantity: '30', delivery_date: '2099-12-30' }],
    skipped: [],
    notes: [],
    problem: '',
    ...changes
  });
  const url = '/purchase-orders/tasks/task-1?assistant_draft=d1';

  it('按 BOM 行认出是采购单里的哪一行，填数量和交期并标出来', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft() as never);
    await open(pageFixture(), url);
    expect(input(1, 'purchase-line-quantity').element.value).toBe('30');
    expect(input(1, 'purchase-line-delivery-date').element.value).toBe('2099-12-30');
    expect(rows()[1].findAll('.is-assistant-filled').length).toBeGreaterThan(1);
    expect(rows()[0].find('.is-assistant-filled').exists()).toBe(false);
    expect(wrapper.get('[data-testid="assistant-draft-notice"]').text()).toContain('选了 1 种料');
  });

  it('不是这张任务单的不填', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft({ task_number: 'RW-9' }) as never);
    await open(pageFixture(), url);
    expect(input(1, 'purchase-line-quantity').element.value).toBe('100');
    expect(wrapper.get('[data-testid="assistant-draft-notice"]').text()).toContain('不是这张任务单的');
  });
});
