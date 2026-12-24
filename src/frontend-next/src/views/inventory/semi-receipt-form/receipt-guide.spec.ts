import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReceiptProduct } from '@/types/internalReceipt';
import ColorReceipt from './modules/color-receipt.vue';
import MetalReceipt from './modules/metal-receipt.vue';

const identity = vi.hoisted(() => ({
  user: { id: 7, is_superuser: false },
  initialized: true,
  identityReady: true,
  identityGeneration: 0,
  identityRequestGeneration: 0,
  hasPermission: () => true
}));
const api = vi.hoisted(() => ({ metal: vi.fn(), cloth: vi.fn(), confirm: vi.fn() }));
const route = vi.hoisted(() => ({ query: {} as Record<string, string> }));
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push: vi.fn(), back: vi.fn() }) }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => identity }));
vi.mock('@/api/internalReceipts', () => ({
  fetchMetalReceiptPreview: api.metal,
  fetchReceiptPreview: api.cloth,
  confirmInternalReceipt: api.confirm,
  findInternalReceipt: vi.fn()
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL', 'CUTTING']),
  fetchScheduleItems: vi.fn().mockResolvedValue({ data: [], meta: { total: 0 } })
}));
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: vi.fn().mockResolvedValue([]) }));

const page = new DOMWrapper(document.body);
const bubble = () => page.find('[data-testid="step-guide"]');
const list = () => page.get('[data-testid="guide-list"]').findAll('li');
const action = (label: string) => page.findAll('.guide-action').find(item => item.text() === label);
let wrapper: VueWrapper;

async function open(component: typeof MetalReceipt | typeof ColorReceipt, props: Record<string, unknown> = {}) {
  window.history.replaceState({ guide: true }, '');
  wrapper = mount(component as typeof MetalReceipt, {
    props,
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
}
async function type(selector: string, value: string) {
  const input = page.get<HTMLInputElement>(selector);
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

const processing = {
  basis_ready: true,
  blockers: [],
  future_blockers: [],
  issued: '200',
  reported_minimum: '100',
  dispatched: '0',
  reserved: '0',
  can_receive: '80',
  operations: [],
  schemes: []
};
const pipe = (id: string, name: string, usage: string, extra = {}) => ({
  bom_line_id: id,
  usage,
  specification: 'Φ22',
  attributes: { part_name: name, material: 'Q195', tube_thickness: '0.8', cutting_length_mm: 650 },
  required: '200',
  received: '0',
  metal_processing: { ...processing, ...extra }
});
const metalPreview = (lines: ReturnType<typeof pipe>[], blockers: string[] = []) => ({
  schedule_product_id: 'plan-1',
  plan_category: 'METAL',
  etag: '"1"',
  production_order: 'HT-1',
  product: '折叠椅',
  product_unit: '把',
  order_quantity: '100',
  receipt_date: '2026-12-24',
  excluded: [],
  zones: [],
  lines,
  metal_processing: { blockers, future_blockers: [] }
});

const piece = (id: string, name: string, extra = {}) => ({
  bom_line_id: id,
  usage: '2',
  stage: '裁剪完成',
  required: '200',
  received: '0',
  can_receive: '200',
  unit: '片',
  attributes: { part_name: name, material: '涤纶', specification: '600D', color: '黑色', unit_name: '片' },
  ...extra
});
const clothPreview = (id: string, lines = [piece('p1', '椅面'), piece('p2', '靠背'), piece('p3', '外袋')]) => ({
  schedule_product_id: id,
  plan_category: 'CUTTING',
  etag: `"${id}"`,
  production_order: 'HT-1',
  product: '折叠椅',
  order_quantity: '100',
  actor: '王小明',
  receipt_date: '2026-12-24',
  excluded: [],
  zones: [],
  lines
});
const choices = ['藏青', '墨绿'].map((color, index) => ({
  id: `plan-${index + 1}`,
  schedule_id: 'pc',
  task_number: 'HT-1',
  line_number: index + 1,
  product: { product_name: '折叠椅', color_name: color },
  planned_quantity: 100,
  unit_name: '把'
})) as unknown as ReceiptProduct[];

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  document.body.innerHTML = '';
  api.confirm.mockResolvedValue({ receipt_number: 'RK-1' });
});
afterEach(() => {
  wrapper?.unmount();
  window.history.replaceState(null, '');
});

describe('教我半成品入库', () => {
  it('金工填一个套数自动算好，填多的指出来改，核对后在确认窗口里提交', async () => {
    route.query = { schedule_product_id: 'plan-1', plan_category: 'METAL' };
    api.metal.mockImplementation(async () =>
      metalPreview([pipe('a', '前腿管', '2'), pipe('b', '扶手管', '1'), pipe('c', '脚管', '')])
    );
    const notify = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await open(MetalReceipt);
    expect(bubble().text()).toContain('这次交了几套？填一个数，每个部位要入多少会自动算好');
    await type('.d1-set-input input', '50');
    expect(bubble().text()).toContain('「前腿管」填得不对：最多 80 支');
    await type('input[aria-label="前腿管本次入库"]', '80');
    // 没有单耗的算不出来，单独问；没有就跳过
    expect(bubble().text()).toContain('「脚管」这次入库多少支？');
    await action('其余的没有，去提交')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('核对一下，对了就点「提交待入库」');
    expect(list().map(item => item.text())).toEqual(['前腿管：80 支', '扶手管：50 支']);
    await page.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('最后看一遍，没错就点「提交申请」');
    expect(api.confirm).not.toHaveBeenCalled();
    await page.get('[data-testid="confirm-receipt"]').trigger('click');
    await flushPromises();
    expect(api.confirm.mock.lastCall![0].lines).toEqual([
      { bom_line_id: 'a', quantity: '80' },
      { bom_line_id: 'b', quantity: '50' }
    ]);
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '入库单交上去了' }));
    expect(bubble().exists()).toBe(false);
  });

  it.each([
    ['还没领料', { issued: '0', reported_minimum: '0', can_receive: '0' }],
    ['还没报工', { reported_minimum: '0', can_receive: '0' }],
    ['直接发去加工了', { can_receive: '0' }],
    ['请先完善工价方案', { basis_ready: false, blockers: ['请先完善工价方案。'], can_receive: '0' }]
  ])('金工不能入库时说清楚%s，可以换一张单', async (reason, extra) => {
    route.query = { schedule_product_id: 'plan-1', plan_category: 'METAL' };
    api.metal.mockImplementation(async () => metalPreview([pipe('a', '前腿管', '2', extra)]));
    await open(MetalReceipt);
    expect(bubble().text()).toContain('这张单现在不能入库');
    expect(bubble().text()).toContain(reason);
    await action('换一张单')!.trigger('click');
    await flushPromises();
    expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true);
  });

  it('裁剪先选颜色、再选裁片，分颜色填套数，核对后直接提交', async () => {
    route.query = { schedule_id: 'pc', plan_category: 'CUTTING' };
    api.cloth.mockImplementation(async (id: string) => clothPreview(id));
    await open(ColorReceipt, { choices, sourceId: '', category: 'CUTTING' });
    expect(bubble().text()).toContain('先选这次交的是哪几种颜色');
    wrapper.getComponent(ElSelect).vm.$emit('change', ['plan-1', 'plan-2']);
    await flushPromises();
    await action('选好了')?.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('这次交了哪几样裁片？点一下就选上，可以选好几样');
    expect(action('都选好了')).toBeUndefined();
    await page.findAll('.print-piece-options button')[0]!.trigger('click');
    expect(bubble().text()).toContain('已选 1 样');
    await action('都选好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('这次每种颜色交了几套？');
    const panel = () => page.find('.color-quantities');
    await vi.waitFor(() => expect(panel().exists()).toBe(true));
    for (const [index, value] of ['30', '20'].entries()) {
      const input = panel().findAll<HTMLInputElement>('input')[index]!;
      input.element.focus();
      // eslint-disable-next-line no-await-in-loop
      await input.setValue(value);
    }
    await action('填好了')!.trigger('click');
    await flushPromises();
    expect(list().map(item => item.text())).toEqual(['藏青 椅面：60 片', '墨绿 椅面：40 片']);
    await page.get('.footer-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledOnce();
    expect(bubble().exists()).toBe(false);
  });

  it('裁片都入过库了就直说；仓库直接入库的页面不出引导', async () => {
    route.query = { schedule_id: 'pc', plan_category: 'CUTTING' };
    api.cloth.mockImplementation(async (id: string) => clothPreview(id, [piece('p1', '椅面', { can_receive: '0' })]));
    await open(ColorReceipt, { choices: [choices[0]], sourceId: 'plan-1', category: 'CUTTING' });
    expect(bubble().text()).toContain('这张单的裁片都入过库了，不用再入');
    wrapper.unmount();
    window.history.replaceState({ guide: true }, '');
    wrapper = mount(ColorReceipt, {
      props: { choices: [choices[0]!], sourceId: 'plan-1', category: 'CUTTING', warehouseDirect: true },
      attachTo: document.body,
      global: { plugins: [ElementPlus] }
    });
    await flushPromises();
    expect(bubble().exists()).toBe(false);
    expect(wrapper.text()).not.toContain('教我填');
  });
});
