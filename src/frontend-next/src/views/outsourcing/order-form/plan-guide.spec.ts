import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as printApi from '@/api/cutPiecePrinting';
import * as api from '@/api/tubeOutsourcing';
import { bubble, currentStep, guideAction, guideContext, guideList, page, sayGuide } from '@/test/guide';
import { planSteps } from './plan-steps';
import type { PlanGuideRow, PlanGuideState } from './plan-steps';
import {
  context,
  cuttingContext,
  cuttingOptions,
  options,
  result,
  row,
  sewingContext,
  threeColorOptions
} from './spec-support';
import OrderFormPage from './index.vue';

const routing = vi.hoisted(() => ({ push: vi.fn(), name: '', path: '/new', query: {} as Record<string, string> }));
vi.mock('vue-router', () => ({ useRoute: () => routing, useRouter: () => routing }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1,
    hasPermission: () => true
  })
}));
vi.mock('@/api/tubeOutsourcing');
vi.mock('@/api/cutPiecePrinting');

let wrapper: VueWrapper;
async function open(query: Record<string, string>, name = '') {
  Object.assign(routing, { query, name });
  window.history.replaceState({ guide: true }, '');
  wrapper = mount(OrderFormPage, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await flushPromises();
}
async function choose(label: string, value: unknown) {
  wrapper
    .findAllComponents(ElSelect)
    .find(select => select.props('ariaLabel') === label || select.attributes('aria-label') === label)!
    .vm.$emit('update:modelValue', value);
  await flushPromises();
}
async function type(selector: string, value: string, index = 0) {
  const input = wrapper.findAll<HTMLInputElement>(selector)[index]!;
  input.element.focus();
  await input.setValue(value);
  await input.trigger('keydown', { key: 'Enter' });
  await flushPromises();
}
async function press(text: string) {
  await page
    .findAll('button')
    .find(item => item.text() === text)!
    .trigger('click');
  await flushPromises();
}
async function pickDate(value: string) {
  const input = wrapper.get<HTMLInputElement>('input[aria-label="统一预计回货日期"]');
  input.element.focus();
  input.element.value = value;
  await input.trigger('input');
  await input.trigger('keydown', { key: 'Enter', code: 'Enter' });
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  window.innerWidth = 1400;
  vi.spyOn(ElNotification, 'success').mockReturnValue({ close: vi.fn() });
  vi.mocked(api.createTubeOrder).mockImplementation(async payload => result(payload));
  vi.mocked(printApi.createPrintOrder).mockImplementation(async payload => result(payload));
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = '';
  window.history.replaceState({}, '');
});

describe('教我开外发单', () => {
  it('车缝：带着任务单进来，问别的款要不要一起，再一步步到保存', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => sewingContext(params.schedule_product_id!));
    await open({ category: 'cutting', schedule_product_id: 'schedule-product' });
    await sayGuide('这张单有 3 款能开，选了 1 款。');
    await guideAction('就这些');
    await sayGuide('哪几个部位送出去车缝？');
    await guideAction('对的');
    await sayGuide('送去哪家加工厂？');
    await choose('统一加工厂', 'factory');
    await sayGuide('哪天送回来？');
    await pickDate('2099-10-14');
    await sayGuide('「座布」加工费多少钱一个？');
    await type('.line-price input', '1.5');
    await sayGuide('核对一下，对了就点「保存车缝外发单」。');
    expect(guideList()).toEqual(['座布：10 个，外厂甲，1.5 元/个']);
    await press('保存车缝外发单');
    await sayGuide('再看一遍，没错就点「确认保存」。');
    await press('确认保存');
    expect(api.createTubeOrder).toHaveBeenCalledOnce();
    expect(ElNotification.success).toHaveBeenCalledWith(
      expect.objectContaining({ title: '外发单 WF-real-response 开好了' })
    );
    expect(bubble().exists()).toBe(false);
  });

  it('丝印：先挑裁片，没挑就关掉的会指回去；只问挑中的那几块', async () => {
    const config = cuttingOptions();
    vi.mocked(printApi.fetchPrintOptions).mockResolvedValue(config);
    vi.mocked(printApi.fetchPrintSource).mockResolvedValue({
      ...cuttingContext(),
      part_flow: true,
      screen_print_pieces: true,
      source_kind: 'CUTTING',
      craft_id: 'printing',
      fees_deferred: false,
      material_rows: [],
      rows: [
        { ...row, unit: '片', part_name: '面片', parent_name: '靠背', order_required: '200' },
        { ...row, unit: '片', component_identity: 'edge', part_name: '围条', order_required: '100' }
      ]
    });
    await open({ schedule_product_id: 'schedule-product' }, 'cut-piece-printing-new');
    await sayGuide('哪几块裁片要丝印？选好点「确定」。');
    await press('取消');
    await sayGuide('点「选择裁片」，选要丝印的。');
    await press('选择裁片');
    await page.get('button[aria-label="靠背 · 面片"]').trigger('click');
    await press('确定');
    await sayGuide('送去哪家加工厂？');
    await choose('统一加工厂', 'factory');
    await pickDate('2099-10-14');
    await sayGuide('「面片」加工费多少钱一片？');
    await type('.line-price input', '0.8');
    await sayGuide('核对一下，对了就点「保存丝印外发单」。');
    expect(guideList()).toEqual(['面片：200 片，测试加工厂，0.8 元/片']);
  });

  it('喷塑：部位带出来，按㎡填单价，一步步到保存', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(structuredClone(options));
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null,
      rows: [
        { ...row, order_required: '2000' },
        { ...row, component_identity: 'back', part_name: '后腿管', unit_area_sqm: null }
      ]
    });
    await open({ schedule_product_id: 'schedule-product' });
    await sayGuide('哪几个部位送去喷塑？');
    await guideAction('对的');
    await sayGuide('送去哪家加工厂？');
    await choose('统一加工厂', 'factory');
    await sayGuide('哪天送回来？');
    await pickDate('2099-10-14');
    await sayGuide('「前腿管」加工费多少钱一㎡？');
    await type('.line-price input', '6.5');
    await sayGuide('「后腿管」没有喷塑面积，计价方式改成「按支」。');
    await choose('后腿管计价方式', 'PIECE');
    await sayGuide('「后腿管」加工费多少钱一支？');
    await type('.line-price input', '0.8', 1);
    await sayGuide('核对一下，对了就点「保存委外加工单」。');
    expect(guideList()).toEqual(['前腿管：2,000 支，测试加工厂，6.5 元/㎡', '后腿管：2,000 支，测试加工厂，0.8 元/支']);
  });

  it('喷塑：几款一起送，同一种管材只问一次', async () => {
    const config = threeColorOptions();
    config.tasks[0]!.products.length = 2;
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => ({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null,
      schedule_product_id: params.schedule_product_id!,
      rows: [{ ...row, order_required: '200', powder_stock_key: 'front' }]
    }));
    await open({ schedule_product_id: 'schedule-product' });
    await sayGuide('这张单有 2 款能开，选了 1 款。');
    await choose('产品', ['product', 'navy']);
    await sayGuide('哪几个部位送去喷塑？');
    await guideAction('对的');
    await sayGuide('送去哪家加工厂？');
    await choose('统一加工厂', 'factory');
    await pickDate('2099-10-14');
    await sayGuide('「前腿管」加工费多少钱一㎡？');
    await type('.powder-grid .line-price input', '6.5');
    await sayGuide('核对一下，对了就点「保存委外加工单」。');
    expect(guideList()).toEqual(['前腿管：400 支，测试加工厂，6.5 元/㎡']);
  });

  it('平时进来没有引导，点“教我填”才有', async () => {
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(threeColorOptions());
    vi.mocked(api.fetchTubeSource).mockImplementation(async params => sewingContext(params.schedule_product_id!));
    await open({ category: 'cutting', schedule_product_id: 'schedule-product' });
    await page.get('button[aria-label="关闭引导"]').trigger('click');
    expect(bubble().exists()).toBe(false);
    await press('教我填');
    await sayGuide('这张单有 3 款能开');
  });
});

describe('每一步说什么', () => {
  const line = (values: Partial<PlanGuideRow> = {}): PlanGuideRow => ({
    name: '座布',
    unit: '个',
    quantity: 10,
    factory: '外厂甲',
    dateIssue: '',
    per: '个',
    areaMissing: false,
    price: '1',
    priceIssue: '',
    ...values
  });
  const base: PlanGuideState = {
    kind: 'SEWING',
    area: '.plan-frame',
    submitText: '保存车缝外发单',
    pending: false,
    hasTask: true,
    chosen: 1,
    available: 1,
    blocked: '',
    picking: false,
    rows: [line()],
    sharedFactory: true,
    feesDeferred: false,
    sendDate: '2026-12-29',
    confirming: false,
    issue: ''
  };
  const say = (values: Partial<PlanGuideState>, ...settled: string[]) =>
    currentStep(planSteps({ ...base, ...values }, guideContext('parts', ...settled)));

  it('还没选任务单、产品开不了、上次提交没回话', () => {
    expect(say({ hasTask: false, chosen: 0 }).text).toBe('给哪张生产任务单开单？');
    expect(say({ chosen: 0 }).text).toBe('开哪几款？');
    expect(say({ blocked: '沙滩椅：BOM 还没核对' })).toMatchObject({
      tip: '沙滩椅：BOM 还没核对',
      action: { label: '换一张单' }
    });
    expect(say({ pending: true }).text).toContain('核对本次提交');
  });

  it('各行送不同厂的，接着指没选的那一行；回货早于发出要改', () => {
    const rows = [line(), line({ name: '靠背', factory: '' })];
    expect(say({ rows }).text).toBe('「靠背」送去哪家加工厂？');
    expect(say({ rows: [line({ dateIssue: 'early' })] }).text).toContain('比发出日期还早');
  });

  it('加工费暂缓的不问单价；有拦着不能保存的，说出原因', () => {
    expect(say({ feesDeferred: true, rows: [line({ price: '', priceIssue: '没填' })] }).list).toEqual([
      '座布：10 个，外厂甲'
    ]);
    expect(say({ issue: '座布：BOM 有变化' })).toMatchObject({ text: '还差一点才能保存。', tip: '座布：BOM 有变化' });
  });
});
