import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElSelect } from 'element-plus';
import { AxiosError, CanceledError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/tubeOutsourcing';
import { useAuthStore } from '@/stores/auth';
import type {
  TubeOrderInput,
  TubeOrderResult,
  TubePendingOrderInput,
  TubeSourceContext
} from '@/types/tubeOutsourcing';
import {
  context,
  fill,
  hardware,
  httpError,
  key,
  mountPage,
  options,
  pageOf,
  pageParts,
  planHeaderFields,
  result,
  row
} from './spec-support';
import OrderFormPage from './index.vue';

const routing = vi.hoisted(() => ({
  push: vi.fn(),
  name: '',
  query: { schedule_product_id: 'schedule-product' } as Record<string, string>
}));
vi.mock('vue-router', () => ({ useRoute: () => routing, useRouter: () => routing }));
vi.mock('@/stores/auth', async () => {
  const { reactive } = await import('vue');
  const state = reactive({
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1,
    hasPermission: () => true
  });
  return { useAuthStore: () => state };
});
const auth = useAuthStore();
function resetIdentity() {
  Object.assign(auth, {
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1
  });
}
vi.mock('@/api/tubeOutsourcing', () => ({
  fetchTubeOptions: vi.fn(),
  fetchTubeSource: vi.fn(),
  createTubeOrder: vi.fn(),
  findTubeOrder: vi.fn()
}));
vi.mock('element-plus', async original => ({
  ...(await original<typeof import('element-plus')>()),
  ElMessage: { warning: vi.fn(), success: vi.fn() }
}));

afterEach(() => vi.restoreAllMocks());

describe('管材建单与异常恢复', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    resetIdentity();
    routing.query = { schedule_product_id: 'schedule-product', source_kind: 'RAW_PIPE' };
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(structuredClone(options));
    vi.mocked(api.fetchTubeSource).mockResolvedValue(structuredClone(context));
    vi.mocked(api.findTubeOrder).mockRejectedValue(httpError(404));
    vi.mocked(api.createTubeOrder).mockImplementation(async payload => result(payload));
  });
  it('普通新建只请求需求计划，不让用户选择材料来源和库区', async () => {
    delete routing.query.source_kind;
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null
    });
    const { wrapper } = await mountPage();
    expect(api.fetchTubeOptions).toHaveBeenCalledWith(undefined, true);
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    for (const name of ['材料来源', '来源仓库', '库区'])
      expect(wrapper.find(`[aria-label="${name}"]`).exists()).toBe(false);
    expect(wrapper.find('.status').exists()).toBe(false);
    wrapper.unmount();
  });
  it('没有仓库库区仍可加载并保存管材需求，旧链接来源不绑定计划', async () => {
    routing.query.zone_id = 'old-zone';
    vi.mocked(api.fetchTubeOptions).mockResolvedValue({ ...structuredClone(options), zones: [] });
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null
    });
    const { wrapper, vm } = await mountPage();
    fill(vm);
    await vm.save();
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({ is_plan: true, source_kind: 'METAL', zone_id: null })
    );
    wrapper.unmount();
  });
  it.each(['uid', 'generation', 'request', 'ready'] as const)(
    'POST在%s边界后迟到成功不清记录、不导航、不提示',
    async boundary => {
      const { wrapper, vm } = await mountPage();
      fill(vm);
      let resolve!: (value: TubeOrderResult) => void;
      vi.mocked(api.createTubeOrder).mockImplementationOnce(
        () =>
          new Promise(done => {
            resolve = done;
          })
      );
      const submitting = vm.save();
      const raw = localStorage.getItem(key)!;
      if (boundary === 'uid') auth.user!.id = 8;
      else if (boundary === 'generation') auth.identityGeneration += 1;
      else if (boundary === 'request') auth.identityRequestGeneration += 1;
      else Object.assign(auth, { identityReady: false });
      resolve(result(JSON.parse(raw) as TubePendingOrderInput));
      await submitting;
      await flushPromises();
      expect(localStorage.getItem(key)).toBe(raw);
      expect(vm.pending).not.toBeNull();
      expect(api.findTubeOrder).not.toHaveBeenCalled();
      expect(routing.push).not.toHaveBeenCalled();
      expect(ElMessage.success).not.toHaveBeenCalled();
      expect(ElMessage.warning).not.toHaveBeenCalled();
      wrapper.unmount();
    }
  );
  it.each([new AxiosError('超时'), httpError(403), new CanceledError('取消')])(
    '旧POST拒绝或取消不从catch发起原UUID查询',
    async cause => {
      const { wrapper, vm } = await mountPage();
      fill(vm);
      let reject!: (cause: unknown) => void;
      vi.mocked(api.createTubeOrder).mockImplementationOnce(
        () =>
          new Promise((_, fail) => {
            reject = fail;
          })
      );
      const submitting = vm.save();
      const raw = localStorage.getItem(key)!;
      if (!('code' in cause) || cause.code !== 'ERR_CANCELED') auth.identityRequestGeneration += 1;
      reject(cause);
      await submitting;
      await flushPromises();
      expect(localStorage.getItem(key)).toBe(raw);
      expect(api.findTubeOrder).not.toHaveBeenCalled();
      expect(api.createTubeOrder).toHaveBeenCalledTimes(1);
      expect(routing.push).not.toHaveBeenCalled();
      expect(ElMessage.warning).not.toHaveBeenCalled();
      wrapper.unmount();
    }
  );
  it('卸载后迟到POST不清原记录或导航', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    let resolve!: (value: TubeOrderResult) => void;
    vi.mocked(api.createTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.save();
    const raw = localStorage.getItem(key)!;
    wrapper.unmount();
    resolve(result(JSON.parse(raw) as TubePendingOrderInput));
    await submitting;
    expect(localStorage.getItem(key)).toBe(raw);
    expect(routing.push).not.toHaveBeenCalled();
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it.each(['', '{broken', '{"client_request_id":"unknown"}'])('unknown历史记录原样隔离：%s', async raw => {
    const unknownKey = 'tube-outsourcing-pending:v1:unknown';
    localStorage.setItem(unknownKey, raw);
    const { wrapper, vm } = await mountPage();
    await vm.save();
    expect(localStorage.getItem(unknownKey)).toBe(raw);
    expect(localStorage.getItem(key)).toBeNull();
    expect(api.fetchTubeOptions).not.toHaveBeenCalled();
    expect(api.findTubeOrder).not.toHaveBeenCalled();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(
      wrapper.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('身份不明'))
    ).toBe(true);
    wrapper.unmount();
  });
  it('未核验身份不访问存储、不加载API并可见阻断原因', async () => {
    Object.assign(auth, { identityReady: false });
    const storage = vi.spyOn(Storage.prototype, 'getItem');
    const { wrapper, vm } = await mountPage();
    await vm.save();
    expect(storage).not.toHaveBeenCalled();
    expect(api.fetchTubeOptions).not.toHaveBeenCalled();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(
      wrapper
        .findAllComponents({ name: 'ElAlert' })
        .some(alert => String(alert.props('title')).includes('身份尚未核验'))
    ).toBe(true);
    wrapper.unmount();
    storage.mockRestore();
  });
  it('存储不可用时不创建请求且显示恢复存储原因', async () => {
    const storage = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    const { wrapper, vm } = await mountPage();
    await vm.save();
    expect(api.fetchTubeOptions).not.toHaveBeenCalled();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(
      wrapper.findAllComponents({ name: 'ElAlert' }).some(alert => String(alert.props('title')).includes('存储不可用'))
    ).toBe(true);
    wrapper.unmount();
    storage.mockRestore();
  });
  it('同身份普通重新核验不改变代次，原请求可正常确认', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    let resolve!: (value: TubeOrderResult) => void;
    vi.mocked(api.createTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.save();
    const raw = localStorage.getItem(key)!;
    auth.user = { ...auth.user! };
    resolve(result(JSON.parse(raw) as TubePendingOrderInput));
    await submitting;
    expect(localStorage.getItem(key)).toBeNull();
    expect(routing.push).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
  it('清理只删除本页读到的原raw，不覆盖另一页面新记录', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    let resolve!: (value: TubeOrderResult) => void;
    vi.mocked(api.createTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.save();
    const original = localStorage.getItem(key)!;
    const newer = '{"client_request_id":"new-page-request"}';
    localStorage.setItem(key, newer);
    resolve(result(JSON.parse(original) as TubePendingOrderInput));
    await submitting;
    expect(localStorage.getItem(key)).toBe(newer);
    expect(vm.pending).not.toBeNull();
    expect(routing.push).not.toHaveBeenCalled();
    expect(ElMessage.success).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('保存请求编号失败时显示阻断，不发送无持久化UUID的POST', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(wrapper.findAllComponents({ name: 'ElAlert' }).length).toBeGreaterThan(0);
    wrapper.unmount();
  });
  it('清理存储抛错时保留原请求，不能成功提示或导航', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    await vm.save();
    expect(localStorage.getItem(key)).not.toBeNull();
    expect(vm.pending).not.toBeNull();
    expect(ElMessage.success).not.toHaveBeenCalled();
    expect(routing.push).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it.each(['', '{broken'])('当前账号损坏或空raw原样保留且不加载API：%s', async raw => {
    localStorage.setItem(key, raw);
    const { wrapper, vm } = await mountPage();
    await vm.save();
    expect(localStorage.getItem(key)).toBe(raw);
    expect(api.fetchTubeOptions).not.toHaveBeenCalled();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(vm.error).toContain('无法读取');
    wrapper.unmount();
  });
  it.each([403, 404])('首次同身份可信%s明确拒绝仍按既有语义清记录', async status => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(status));
    await vm.save();
    expect(localStorage.getItem(key)).toBeNull();
    expect(vm.pending).toBeNull();
    expect(api.findTubeOrder).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it.each([403, 404])('未知请求历史重放收到%s保留原UUID、payload和revision', async status => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.save();
    const raw = localStorage.getItem(key)!;
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(status));
    await vm.save();
    expect(localStorage.getItem(key)).toBe(raw);
    expect(JSON.stringify(vm.pending)).toBe(raw);
    expect(api.createTubeOrder).toHaveBeenLastCalledWith(JSON.parse(raw));
    wrapper.unmount();
  });
  it.each([httpError(404), new CanceledError('取消')])('原UUID迟到404或取消不在catch重放POST', async cause => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.save();
    const raw = localStorage.getItem(key)!;
    let reject!: (cause: unknown) => void;
    vi.mocked(api.findTubeOrder).mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        })
    );
    vi.mocked(api.createTubeOrder).mockClear();
    vi.mocked(ElMessage.warning).mockClear();
    const recovering = vm.save();
    if (cause.code !== 'ERR_CANCELED') auth.identityRequestGeneration += 1;
    reject(cause);
    await recovering;
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBe(raw);
    expect(ElMessage.warning).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('沿用原表单新建委外总单，管材不再选择或提交五金', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      material_rows: [structuredClone(hardware)],
      material_source_revision: 'material-revision'
    });
    const { wrapper, vm } = await mountPage();
    expect(wrapper.findAll('.source-fields > label').map(field => field.attributes('title'))).toEqual(planHeaderFields);
    expect(api.fetchTubeSource).toHaveBeenCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    expect(vm.rows[0]!.quantity).toBe('2000');
    expect(vm.materialRows).toEqual([]);
    expect(wrapper.find('[aria-controls="hardware-items"]').exists()).toBe(false);
    expect(wrapper.find('#hardware-items').exists()).toBe(false);
    fill(vm);
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({
        is_plan: true,
        schedule_product_id: 'schedule-product',
        lines: [
          {
            component_identity: 'front',
            quantity: '600',
            factory_id: 'factory',
            price_unit: 'SQUARE_METER',
            unit_price: '0.15',
            expected_return_date: '2099-10-14'
          }
        ]
      })
    );
    expect(vi.mocked(api.createTubeOrder).mock.calls[0]![0]).not.toHaveProperty('materials');
    wrapper.unmount();
  });
  it('采购入库参考只显示折合支数，默认计划数量仍取BOM', async () => {
    const reference = {
      quantity: '2400',
      unit: '支' as const,
      purchased_quantity: '400',
      purchase_unit: '根',
      conversion_note: '采购实际入库400根 × BOM每根6支 = 2400支。'
    };
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [{ ...row, purchase_reference: reference }]
    });
    const { wrapper, vm } = await mountPage();
    expect(wrapper.findAll('#tube-items th').map(item => item.text())).toContain('采购入库参考（支）');
    expect(wrapper.get('.purchase-reference').text()).toBe('2,400');
    expect(wrapper.find('.purchase-reference small').exists()).toBe(false);
    expect(wrapper.get('.purchase-reference').attributes('title')).toBe(reference.conversion_note);
    expect(vm.rows[0]!.quantity).toBe('2000');
    vm.rows[0]!.purchase_reference = {
      ...reference,
      quantity: null,
      purchased_quantity: null,
      conversion_note: '采购根数缺失，无法换算。'
    };
    await flushPromises();
    expect(wrapper.get('.purchase-reference').text()).toBe('—');
    expect(wrapper.find('.purchase-reference small').exists()).toBe(false);
    wrapper.unmount();
  });
  it('需求计划可超过BOM和当前库存，建单不要求整根数量', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [{ ...row, stock_quantity: '0', max_quantity: '0' }]
    });
    const { wrapper, vm } = await mountPage();
    expect(api.fetchTubeSource).toHaveBeenCalledWith(expect.objectContaining({ is_plan: true }));
    expect(vm.rows[0]!.quantity).toBe('2000');
    fill(vm);
    vm.rows[0]!.quantity = '2501';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          {
            component_identity: 'front',
            quantity: '2501',
            factory_id: 'factory',
            price_unit: 'SQUARE_METER',
            unit_price: '0.15',
            expected_return_date: '2099-10-14'
          }
        ]
      })
    );
    wrapper.unmount();
  });
  it.each(['600', '0', null])('管材采购入库参考%s支不限制需求计划，数量可填写并超过参考保存', async quantity => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [{ ...row, purchase_reference: { ...row.purchase_reference!, quantity } }]
    });
    const { wrapper, vm } = await mountPage();
    expect(vm.rows[0]!.quantity).toBe('2000');
    const input = wrapper
      .findAllComponents({ name: 'ElInput' })
      .find(item => item.attributes('aria-label') === '前腿管外发支数')!;
    expect(input.props('disabled')).toBe(false);
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '0.15';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    input.vm.$emit('update:modelValue', '2500');
    await flushPromises();
    expect(vm.rows[0]!.quantity).toBe('2500');
    await vm.loadSource(true);
    expect(vm.rows[0]!.quantity).toBe('2500');
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({ lines: [expect.objectContaining({ quantity: '2500' })] })
    );
    expect(ElMessage.warning).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('计划数量拒绝负数小数文字，刷新保留人工改量和空白', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    for (const value of ['-1', '1.5', '1e3', 'invalid']) {
      vm.rows[0]!.quantity = value;
      vm.checkDispatch();
      expect(vm.dialog).toBe('');
    }
    vm.rows[0]!.quantity = '2100';
    await vm.loadSource(true);
    expect(vm.rows[0]!.quantity).toBe('2100');
    vm.rows[0]!.quantity = '';
    await vm.loadSource(true);
    expect(vm.rows[0]!.quantity).toBe('');
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('计划保存确认仍显示管材材质、加工厂和单价', async () => {
    const wrapper = shallowMount(OrderFormPage, {
      global: {
        plugins: [ElementPlus],
        renderStubDefaultSlot: true,
        stubs: {
          ...pageParts,
          AppWindowDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot /></section>' }
        }
      }
    });
    await flushPromises();
    const vm = pageOf(wrapper);
    vm.returnDate = '2099-10-14';
    fill(vm);
    vm.rows[0]!.quantity = '601';
    vm.checkDispatch();
    await flushPromises();
    expect(wrapper.get('.confirm-table').text()).toContain('Q195');
    expect(wrapper.get('.confirm-table').text()).toContain('测试加工厂');
    expect(wrapper.get('.confirm-table').text()).not.toContain('折合');
    expect(wrapper.text()).not.toContain('材料来源');
    expect(wrapper.text()).toContain('空白或0不纳入本单');
    expect(wrapper.text()).toContain('刷新BOM');
    expect(wrapper.text()).toContain('后续可分次外发、独立分次入库');
    expect(wrapper.text()).not.toContain('整单只登记一次');
    wrapper.unmount();
  });
  it('喷塑新建自动展开任务单和产品，单款也需手选，选厂和日期后定位到首个可填单价', async () => {
    routing.query = {};
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [{ ...row, component_identity: 'blocked', part_name: '禁用管', blockers: ['资料不完整'] }, row]
    });
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    const input = (label: string) => wrapper.get<HTMLInputElement>(`input[aria-label="${label}"]`).element;
    const popup = (field: HTMLInputElement) => document.getElementById(field.getAttribute('aria-controls')!)!;
    async function selectFirst(label: string) {
      const field = input(label);
      expect(document.activeElement).toBe(field);
      expect(field.getAttribute('aria-expanded')).toBe('true');
      popup(field).querySelector<HTMLElement>('[role="option"]')!.click();
      await flushPromises();
    }
    try {
      await flushPromises();
      await selectFirst('生产任务单');
      expect(popup(input('产品')).querySelector('[role="option"]')?.getAttribute('aria-selected')).toBe('false');
      expect(api.fetchTubeSource).not.toHaveBeenCalled();
      await selectFirst('产品');
      expect(popup(input('产品')).querySelector('[role="option"]')?.getAttribute('aria-selected')).toBe('true');
      expect(api.fetchTubeSource).toHaveBeenCalledTimes(1);
      input('统一加工厂')
        .closest('.el-select__wrapper')!
        .dispatchEvent(new MouseEvent('click', { bubbles: true }));
      await flushPromises();
      await selectFirst('统一加工厂');
      const date = input('统一预计回货日期');
      expect(document.activeElement).toBe(date);
      expect(date.getAttribute('aria-expanded')).toBe('true');
      const day = popup(date).querySelector<HTMLElement>('td.available .el-date-table-cell__text')!;
      day.click();
      await flushPromises();
      expect(document.activeElement).toBe(input('前腿管加工单价'));
      date.focus();
      await flushPromises();
      day.click();
      await flushPromises();
      expect(document.activeElement).toBe(input('前腿管加工单价'));
      expect(api.createTubeOrder).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('指定产品入口保留原产品，确认更换任务后清空产品和明细并等待手选', async () => {
    const config = structuredClone(options);
    const task = config.tasks[0]!;
    config.tasks.push({
      ...task,
      id: 'next',
      task_number: 'SC-next',
      products: [{ ...task.products[0]!, id: 'next-product', schedule_product_id: 'next-schedule' }]
    });
    vi.mocked(api.fetchTubeOptions).mockResolvedValue(config);
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    const vm = pageOf(wrapper);
    const clickDialogButton = async (name: string) => {
      Array.from(document.querySelectorAll('button'))
        .find(button => button.textContent?.trim() === name)!
        .click();
      await flushPromises();
    };
    try {
      await flushPromises();
      const field = wrapper.get('label[title="产品"]').getComponent(ElSelect);
      expect(field.props('modelValue')).toEqual(['product']);
      fill(vm);
      wrapper.get<HTMLInputElement>('input[aria-label="生产任务单"]').element.focus();
      vm.requestChange('task', 'next');
      await flushPromises();
      await clickDialogButton('保留当前填写');
      expect(field.props('modelValue')).toEqual(['product']);
      expect(vm.rows[0]!.unitPrice).toBe('0.15');
      vm.requestChange('task', 'next');
      await flushPromises();
      await clickDialogButton('确认更换');
      expect(wrapper.get('label[title="生产任务单"]').getComponent(ElSelect).props('modelValue')).toBe('next');
      expect(field.props('modelValue')).toEqual([]);
      expect(vm.rows).toHaveLength(0);
      expect(api.fetchTubeSource).toHaveBeenCalledTimes(1);
      const input = wrapper.get<HTMLInputElement>('input[aria-label="产品"]').element;
      expect(document.activeElement === input).toBe(true);
      expect(input.getAttribute('aria-expanded')).toBe('true');
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('统一和逐行加工厂下拉显示档案备注，选中后显示厂名', async () => {
    const remark = '收货请先联系';
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      factories: [
        { ...options.factories[0]!, remark },
        { ...options.factories[1]!, remark: '' }
      ]
    });
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    try {
      await flushPromises();
      for (const label of ['统一加工厂', '前腿管加工厂']) {
        const field = wrapper.get<HTMLInputElement>(`input[aria-label="${label}"]`);
        const select = field.element.closest('.el-select')!;
        select.querySelector<HTMLElement>('.el-select__wrapper')!.click();
        await flushPromises();
        const menu = document.getElementById(field.attributes('aria-controls')!)!;
        const choices = [...menu.querySelectorAll<HTMLElement>('[role="option"]')];
        expect(choices.map(choice => choice.textContent?.trim())).toEqual([`测试加工厂（${remark}）`, '五金加工厂']);
        choices[0]!.click();
        await flushPromises();
        expect(select.querySelector('.el-select__placeholder')?.textContent).toBe('测试加工厂');
      }
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('逐行改成不同厂和日期后，统一栏变空并能再选原值覆盖所有参与行', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [row, { ...row, component_identity: 'rear', part_name: '后腿管' }]
    });
    const target = document.body.appendChild(document.createElement('div'));
    const wrapper = mount(OrderFormPage, { attachTo: target, global: { plugins: [ElementPlus] } });
    const input = (label: string) => wrapper.get<HTMLInputElement>(`input[aria-label="${label}"]`);
    const selectText = (label: string) => input(label).element.closest('.el-select')!.textContent;
    async function chooseFactory(label: string, name: string) {
      const field = input(label);
      field.element.closest('.el-select')!.querySelector<HTMLElement>('.el-select__wrapper')!.click();
      await flushPromises();
      const menu = document.getElementById(field.attributes('aria-controls')!)!;
      const choices = [...menu.querySelectorAll<HTMLElement>('[role="option"]')];
      choices.find(option => option.textContent?.trim() === name)!.click();
      await flushPromises();
    }
    async function chooseDate(label: string, value: string) {
      const date = input(label);
      await date.setValue(value);
      await date.trigger('keydown', { code: 'Enter', key: 'Enter' });
      await flushPromises();
    }
    try {
      await flushPromises();
      await chooseFactory('统一加工厂', '测试加工厂');
      await chooseDate('统一预计回货日期', '2099-10-14');
      await chooseFactory('后腿管加工厂', '五金加工厂');
      await chooseDate('后腿管预计回货日期', '2099-10-16');
      expect(selectText('统一加工厂')).not.toContain('测试加工厂');
      expect(input('统一预计回货日期').element.value).toBe('');
      await chooseFactory('统一加工厂', '测试加工厂');
      await chooseDate('统一预计回货日期', '2099-10-14');
      for (const part of ['前腿管', '后腿管']) {
        expect(selectText(`${part}加工厂`)).toContain('测试加工厂');
        expect(input(`${part}预计回货日期`).element.value).toBe('2099-10-14');
        await input(`${part}外发支数`).setValue('0');
      }
      expect(selectText('统一加工厂')).toContain('测试加工厂');
      expect(input('统一预计回货日期').element.value).toBe('2099-10-14');
    } finally {
      wrapper.unmount();
      target.remove();
    }
  });
  it('管材可只填逐行日期，统一修改能覆盖现有行，日期过早不能保存', async () => {
    const second = { ...row, component_identity: 'rear', part_name: '后腿管' };
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...structuredClone(context), rows: [row, second] });
    const { wrapper, vm } = await mountPage(true);
    try {
      vm.returnDate = '';
      for (const line of vm.rows) {
        line.factoryId = 'factory';
        line.unitPrice = '1';
      }
      const pickers = wrapper.findAllComponents({ name: 'ElDatePicker' });
      const setDate = async (label: string, date: string) => {
        pickers.find(picker => picker.attributes('aria-label') === label)!.vm.$emit('update:modelValue', date);
        await flushPromises();
      };
      await setDate('前腿管预计回货日期', '2099-10-20');
      await vm.save();
      expect(ElMessage.warning).toHaveBeenLastCalledWith(
        expect.objectContaining({ message: '后腿管：请填写预计回货日期。' })
      );
      await setDate('统一预计回货日期', '2099-10-15');
      expect(
        pickers.filter(p => p.attributes('aria-label')?.includes('管预计')).map(p => p.props('modelValue'))
      ).toEqual(['2099-10-15', '2099-10-15']);
      await setDate('统一预计回货日期', '');
      await setDate('前腿管预计回货日期', '2000-01-01');
      await setDate('后腿管预计回货日期', '2099-10-16');
      await vm.save();
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      expect(ElMessage.warning).toHaveBeenLastCalledWith(
        expect.objectContaining({ message: '前腿管：预计回货日期不能早于计划发出日期。' })
      );
      await setDate('前腿管预计回货日期', '2099-10-14');
      await vm.loadSource(true);
      vm.checkDispatch();
      await flushPromises();
      expect(wrapper.get('.confirm-table').text()).toContain('2099-10-16');
      await vm.save();
      const data = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
      expect(data.expected_return_date).toBe('2099-10-16');
      expect(data.lines.map(line => line.expected_return_date)).toEqual(['2099-10-14', '2099-10-16']);
    } finally {
      wrapper.unmount();
    }
  });
  it('未入库直发建计划不要求主库区，不加载管材五金', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null,
      material_rows: [structuredClone(hardware)]
    });
    const { wrapper, vm } = await mountPage();
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    expect(vm.context?.source_kind).toBe('METAL');
    expect(vm.materialRows).toEqual([]);
    wrapper.unmount();
  });
  it('全空或全零不能进入保存确认，正数必须填写厂家', async () => {
    const { wrapper, vm } = await mountPage();
    vm.checkDispatch();
    expect(vm.dialog).toBe('');
    vm.rows[0]!.quantity = '0';
    vm.checkDispatch();
    expect(vm.dialog).toBe('');
    vm.rows[0]!.quantity = '600';
    vm.checkDispatch();
    expect(vm.dialog).toBe('');
    vm.rows[0]!.factoryId = 'factory';
    vm.rows[0]!.unitPrice = '0';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it('超时后锁定原请求，回查未找到时也只使用原内容重试', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.save();
    const first = JSON.parse(JSON.stringify(vi.mocked(api.createTubeOrder).mock.calls[0]![0])) as TubeOrderInput;
    expect(vm.pending?.client_request_id).toBe(first.client_request_id);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual(first);
    expect(api.findTubeOrder).toHaveBeenCalledWith(first.client_request_id);
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.createTubeOrder).mock.calls[1]![0]).toEqual(first);
    expect(localStorage.getItem(key)).toBeNull();
    expect(vm.pending).toBeNull();
    expect(vm.rows[0]!.quantity).toBe('');
    wrapper.unmount();
  });
  it('超时后查到成功单据时不再次POST', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockImplementationOnce(async payload => {
      vi.mocked(api.findTubeOrder).mockResolvedValue(result(payload));
      throw new AxiosError('超时', 'ECONNABORTED');
    });
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledTimes(1);
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    wrapper.unmount();
  });
  it('412刷新额度并保留输入，下一次复核生成新编号', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(412));
    vi.mocked(api.fetchTubeSource).mockResolvedValue({ ...context, source_revision: 'revision-2' });
    await vm.save();
    const first = vi.mocked(api.createTubeOrder).mock.calls[0]![0];
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(vm.rows[0]!.quantity).toBe('600');
    expect(vm.error).toBe('');
    expect(ElMessage.warning).toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('重新核对') })
    );
    await vm.save();
    const next = vi.mocked(api.createTubeOrder).mock.calls[1]![0];
    expect(next.client_request_id).not.toBe(first.client_request_id);
    expect(next.source_revision).toBe('revision-2');
    wrapper.unmount();
  });
  it('服务端400校验仅显示气泡，不在页面顶部重复展示', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null
    });
    const { wrapper, vm } = await mountPage();
    fill(vm);
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(400));
    await vm.save();
    await flushPromises();
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.objectContaining({ message: '状态 400' }));
    expect(vm.error).toBe('');
    expect(wrapper.findComponent({ name: 'ElAlert' }).exists()).toBe(false);
    expect(vm.rows[0]!.quantity).toBe('600');
    expect(vm.rows[0]!.factoryId).toBe('factory');
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    wrapper.unmount();
  });
  it('旧额度响应不覆盖较新响应', async () => {
    const { wrapper, vm } = await mountPage();
    let finish!: (value: TubeSourceContext) => void;
    vi.mocked(api.fetchTubeSource)
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ ...context, source_revision: 'latest', rows: [{ ...row, max_quantity: '600' }] });
    const old = vm.loadSource();
    await vm.loadSource();
    finish(context);
    await old;
    expect(vm.context?.source_revision).toBe('latest');
    expect(vm.rows[0]!.max_quantity).toBe('600');
    wrapper.unmount();
  });
  it('半成品库存为0仍可按BOM建计划，不为找库存自动切换库区', async () => {
    const empty = { ...context, source_kind: 'METAL' as const, zone_id: null, rows: [{ ...row, max_quantity: '0' }] };
    const { wrapper, vm } = await mountPage();
    vi.mocked(api.fetchTubeSource).mockReset();
    vi.mocked(api.fetchTubeSource).mockResolvedValue(empty);
    await vm.loadSource(false);
    await flushPromises();
    expect(api.fetchTubeSource).toHaveBeenCalledExactlyOnceWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    expect(wrapper.find('.plan-warning').exists()).toBe(false);
    expect(vm.rows[0]!.quantity).toBe('2000');
    wrapper.unmount();
  });
  it('独立管材单只核对原编号，已成功就打开原单，不再读取原库区及发料额度', async () => {
    const payload: TubePendingOrderInput = {
      is_plan: false,
      client_request_id: 'existing-request',
      source_revision: 'old-revision',
      schedule_product_id: 'schedule-product',
      source_kind: 'RAW_PIPE',
      zone_id: 'zone-other',
      planned_dispatch_date: '2026-09-29',
      expected_return_date: '2026-10-14',
      remark: '',
      lines: [{ component_identity: 'front', quantity: '600', factory_id: 'factory' }]
    };
    localStorage.setItem(key, JSON.stringify(payload));
    vi.mocked(api.findTubeOrder).mockResolvedValue(result(payload));
    const { wrapper, vm } = await mountPage();
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(api.fetchTubeOptions).not.toHaveBeenCalled();
    expect(api.fetchTubeSource).not.toHaveBeenCalled();
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.objectContaining({ message: '已查到原管材外发单 WF-real-response。' })
    );
    expect(routing.push).toHaveBeenCalledExactlyOnceWith({
      name: 'workshop-outsourcing-tube-detail',
      params: { id: 'saved-order' }
    });
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(api.findTubeOrder).toHaveBeenCalledWith('existing-request');
    wrapper.unmount();
  });
  it('管材默认按平方米显示面积并精确计算金额，切换按支后保留选择', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    await flushPromises();
    expect(vm.rows[0]!.priceUnit).toBe('SQUARE_METER');
    expect(vm.totalArea).toBe('75.0000');
    expect(wrapper.get('#tube-items').text()).not.toContain('单支');
    expect(wrapper.get('#tube-items').text()).toContain('75㎡');
    for (const value of ['', '-1', '1e2', '0.151']) {
      vm.rows[0]!.unitPrice = value;
      vm.checkDispatch();
      expect(vm.dialog).toBe('');
    }
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    vm.rows[0]!.unitPrice = '0';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    vm.rows[0]!.unitPrice = '0.15';
    await flushPromises();
    expect(vm.plannedAmount).toBe('11.25');
    expect(wrapper.get('.planned-amount').text()).toContain('11.25 元');
    expect(wrapper.get('#tube-items').text()).toContain('计价方式');
    vm.rows[0]!.priceUnit = 'PIECE';
    await flushPromises();
    expect(vm.plannedAmount).toBe('90.00');
    await vm.loadSource(true);
    expect(vm.rows[0]!.unitPrice).toBe('0.15');
    expect(vm.rows[0]!.priceUnit).toBe('PIECE');
    wrapper.unmount();
  });
  it('各部位可独立选择按支或按平方米计价', async () => {
    const second = {
      ...structuredClone(row),
      component_identity: 'back',
      bom_line_id: 'bom-back',
      part_name: '后腿管',
      unit_area_sqm: '0.2500'
    };
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [structuredClone(row), second]
    });
    const { wrapper, vm } = await mountPage();
    Object.assign(vm.rows[0]!, { quantity: '600', factoryId: 'factory', unitPrice: '0.15', priceUnit: 'PIECE' });
    Object.assign(vm.rows[1]!, { quantity: '20', factoryId: 'factory', unitPrice: '2.00', priceUnit: 'SQUARE_METER' });
    await flushPromises();
    expect(vm.plannedAmount).toBe('100.00');
    wrapper.unmount();
  });
  it('缺少有效面积时默认按平方米并阻止保存，改按支后可继续', async () => {
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      rows: [{ ...structuredClone(row), unit_area_sqm: null }]
    });
    const { wrapper, vm } = await mountPage();
    fill(vm);
    expect(vm.rows[0]!.priceUnit).toBe('SQUARE_METER');
    vm.checkDispatch();
    expect(vm.dialog).toBe('');
    expect(ElMessage.warning).toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('改为按支') })
    );
    vm.rows[0]!.priceUnit = 'PIECE';
    vm.checkDispatch();
    expect(vm.dialog).toBe('confirm');
    wrapper.unmount();
  });
  it('管材新请求提交逐部位计价方式', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    await vm.save();
    expect(api.createTubeOrder).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          expect.objectContaining({ component_identity: 'front', price_unit: 'SQUARE_METER', unit_price: '0.15' })
        ]
      })
    );
    wrapper.unmount();
  });
  it.each([httpError(403), new AxiosError('超时')])(
    '旧独立管材单回查失败时保留原始内容，手动核对仍只查原编号',
    async cause => {
      const payload: TubePendingOrderInput = {
        client_request_id: 'legacy-request',
        source_revision: 'old-revision',
        schedule_product_id: 'schedule-product',
        source_kind: 'RAW_PIPE',
        zone_id: 'zone',
        planned_dispatch_date: '2026-09-29',
        expected_return_date: '2026-10-14',
        remark: '',
        lines: [{ component_identity: 'front', quantity: '600', factory_id: 'factory' }],
        material_source_revision: 'old-material',
        materials: [{ bom_line_id: 'hardware', component_identity: 'front', quantity: '2.5', zone_id: 'hardware-zone' }]
      };
      localStorage.setItem(key, JSON.stringify(payload));
      vi.mocked(api.findTubeOrder).mockRejectedValueOnce(cause).mockResolvedValueOnce(result(payload));
      const { wrapper, vm } = await mountPage();
      expect(vm.pending).toEqual(payload);
      expect(localStorage.getItem(key)).toBe(JSON.stringify(payload));
      expect(vm.rows).toHaveLength(0);
      expect(vm.materialRows).toHaveLength(0);
      expect(vm.error).toContain('核对本次提交');
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      await vm.save();
      expect(api.createTubeOrder).not.toHaveBeenCalled();
      expect(api.findTubeOrder).toHaveBeenCalledTimes(2);
      expect(api.findTubeOrder).toHaveBeenLastCalledWith('legacy-request');
      expect(localStorage.getItem(key)).toBeNull();
      wrapper.unmount();
    }
  );
  it('不覆盖其他页面留下的未确认请求', async () => {
    const { wrapper, vm } = await mountPage();
    fill(vm);
    localStorage.setItem(key, 'existing-record');
    await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBe('existing-record');
    wrapper.unmount();
  });
  it.each([false, true])('独立管材单回查404时提示按总单重填，不重发、不照搬原单，手动核对 %s', async manual => {
    const payload: TubePendingOrderInput = {
      client_request_id: 'legacy-rejected',
      source_revision: 'old-revision',
      schedule_product_id: 'schedule-product',
      source_kind: 'RAW_PIPE',
      zone_id: 'zone',
      planned_dispatch_date: '2026-09-29',
      expected_return_date: '2026-10-14',
      remark: '',
      lines: [{ component_identity: 'front', quantity: '600', factory_id: 'factory' }]
    };
    localStorage.setItem(key, JSON.stringify(payload));
    if (manual) vi.mocked(api.findTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    vi.mocked(api.fetchTubeSource).mockResolvedValue({
      ...structuredClone(context),
      source_kind: 'METAL',
      zone_id: null
    });
    const { wrapper, vm } = await mountPage();
    if (manual) await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(api.fetchTubeOptions).toHaveBeenCalledExactlyOnceWith(undefined, true);
    expect(api.fetchTubeSource).toHaveBeenLastCalledWith({
      schedule_product_id: 'schedule-product',
      category: 'tube',
      is_plan: true
    });
    expect(vm.context?.source_kind).toBe('METAL');
    expect(vm.pending).toBeNull();
    expect(vm.rows[0]!.unitPrice).toBe('');
    expect(vm.rows[0]!.quantity).toBe('2000');
    expect(vm.rows[0]!.factoryId).toBe('');
    expect(localStorage.getItem(key)).toBeNull();
    expect(ElMessage.warning).toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('请按委外总单重新填写') })
    );
    wrapper.unmount();
  });
  it('旧管材请求恢复编辑后重新取可建产品，移除已建单的原选择', async () => {
    const payload = {
      client_request_id: 'old-tube-request',
      source_revision: 'old',
      schedule_product_id: 'schedule-product',
      is_plan: true,
      source_kind: 'METAL',
      zone_id: null,
      planned_dispatch_date: '2026-12-04',
      expected_return_date: '2026-12-10',
      remark: '',
      lines: [
        { component_identity: 'front', factory_id: 'factory', quantity: '2', unit_price: '1', price_unit: 'PIECE' }
      ]
    };
    localStorage.setItem(key, JSON.stringify(payload));
    vi.mocked(api.fetchTubeOptions).mockImplementation(async (_category, forCreation) =>
      forCreation ? { ...options, tasks: [] } : structuredClone(options)
    );
    vi.mocked(api.createTubeOrder).mockRejectedValueOnce(httpError(400));
    const { wrapper, vm } = await mountPage();
    try {
      expect(vm.pending).toEqual(payload);
      await vm.save();
      expect(api.fetchTubeOptions).toHaveBeenLastCalledWith(undefined, true);
      expect(vm.pending).toBeNull();
      for (const label of ['生产任务单', '产品']) {
        expect(
          wrapper
            .findAllComponents(ElSelect)
            .find(select => select.attributes('aria-label') === label)!
            .props('modelValue')
        ).toEqual(label === '产品' ? [] : '');
      }
      expect(vm.rows).toHaveLength(0);
    } finally {
      wrapper.unmount();
    }
  });
  it('损坏的本地待核对记录阻止新写入并给出错误', async () => {
    localStorage.setItem(key, JSON.stringify({ client_request_id: 'existing', lines: [{ quantity: 600 }] }));
    const { wrapper, vm } = await mountPage();
    expect(vm.error).toContain('待核对请求记录无法读取');
    await vm.save();
    expect(api.createTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).not.toBeNull();
    wrapper.unmount();
  });
});
