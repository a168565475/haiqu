import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import { openAfterLoad } from '../shared/open-after-load';
import { uploading } from '../shared/uploads';
import OrderFlow from '../order-detail/modules/order-flow.vue';
import OrderEdit from './index.vue';

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
const route = vi.hoisted(() => ({
  name: 'biz-order-create',
  path: '/x',
  fullPath: '/x',
  params: {} as object,
  query: {},
  meta: {}
}));
vi.mock('vue-router', async original => ({
  ...(await original<object>()),
  useRoute: () => route,
  useRouter: () => router
}));
const auth = vi.hoisted(() => ({ user: { is_superuser: true }, hasPermission: (_code: string) => true }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/businessPurchasing');

const options = {
  buyers: [{ id: 'b1', full_name: '甲公司', short_name: '甲', return_address: '', is_disabled: false }],
  suppliers: [
    { id: 's1', full_name: '一号工厂', short_name: '一号', pinyin: 'yhgc yihaogongchang yh yihao', is_disabled: false }
  ],
  employees: [
    { id: 'e1', name: '业务甲', alias: '', pinyin: 'ywj yewujia', jobs: ['salesperson'] },
    {
      id: 'e2',
      name: '中台乙',
      alias: '',
      pinyin: 'zty zhongtaiyi',
      jobs: ['purchaser', 'order_follower', 'inspector']
    }
  ],
  payment_terms: [
    { value: 'D20_ON_DELIVERY', label: '20% 定金 + 80% 尾款现结' },
    { value: 'OTHER', label: '其他' }
  ],
  template: {
    id: 't1',
    version_number: 1,
    created_at: '',
    content: {
      clauses: [
        { key: 'goods', title: '供货说明', body: '' },
        { key: 'delivery', title: '交货期限', body: '[[红大:{交期}]]逾期按约定处理。' },
        { key: 'packing', title: '包装', body: '[[红大:{包装}]]，箱唛待定。', fill: '五层纸箱' },
        { key: 'payment', title: '付款方式', body: '{付款方式}' }
      ],
      payment_sentences: { D20_ON_DELIVERY: { taxed: '20%定金，余款发货前付清。', untaxed: '' } },
      overridden_sentences: { ON_DELIVERY: { taxed: '定金{定金}元，余款{余款}元。', untaxed: '' } }
    }
  },
  phrases: ['五层纸箱', '全盖纸箱'].map((text, index) => ({
    id: text,
    kind: 'PACKING',
    label: '',
    text,
    used_count: 1,
    is_default: !index
  })),
  me: 'e1'
};
const line = {
  id: 'l1',
  key: 'l1',
  color: '灰',
  color_image: null,
  quantity: 100,
  cartons: null,
  unit_price: '10',
  amount: '1000',
  is_sample: false
};
const content = {
  order_no: 'T1',
  buyer: 'b1',
  supplier: 's1',
  salesperson: 'e1',
  purchaser: null,
  inspector: null,
  order_follower: null,
  signed_on: '2026-12-01',
  delivery_kind: 'DATE',
  delivery_on: '2027-01-15',
  delivery_days: null,
  delivery_ready_on: null,
  delivery_text: '',
  payment_term: 'D20_ON_DELIVERY',
  payment_text: '',
  taxed: true,
  deposit_overridden: false,
  deposit_amount: '200.00',
  internal_note: '',
  template_version: 't1',
  template_outdated: false,
  template: options.template.content,
  clauses: options.template.content.clauses,
  products: [{ id: 'p1', name: '椅', specs: [], note: '', internal_note: '', images: [], lines: [line] }],
  batches: [],
  attachments: []
};
const detail = {
  ...content,
  id: 'o1',
  status: 'DRAFT',
  problems: [],
  duplicate_count: 0,
  allowed_actions: ['edit', 'generate', 'choose_supplier'],
  row: { stage: 'NO_CONTRACT', stage_label: '待出合同', supplier_name: '一号', payment_label: '', delivery_on: null },
  totals: { quantity: 100, cartons: '0', amount: '1000.00' },
  people: { purchaser: null },
  imported_from: '',
  status_reason: '',
  supplier_name: '一号工厂',
  created_by: '业务甲',
  created_at: '2026-12-30T01:00:00Z',
  contracts: [],
  contract_outdated: false,
  payments: [],
  shipments: [],
  changed_clauses: [],
  review: { status: '', files: [], reviewers: [], sent_at: null, at: null, by: '', reason: '', sent_by: '' },
  steps: Object.fromEntries(
    ['supplier', 'contract', 'signed', 'review', 'pay', 'ship', 'invoice'].map(key => [
      key,
      { state: 'todo', note: '', percent: null, late: false }
    ])
  )
};

let wrapper: VueWrapper;
async function open(params: object = {}) {
  Object.assign(route, { params });
  wrapper = mount(OrderEdit, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await flushPromises();
}
const input = (id: string) => wrapper.find<HTMLInputElement>(`[data-testid="${id}"] input, input[data-testid="${id}"]`);
const click = async (text: string) => {
  await wrapper
    .findAll('button')
    .find(item => item.text() === text)!
    .trigger('click');
  await flushPromises();
};
/** 点操作栏下拉里的一项 */
const act = async (label: string) => {
  wrapper
    .findComponent(OrderFlow)
    .vm.actions.find(row => row.label === label)!
    .run();
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  Object.assign(auth, { user: { is_superuser: true }, hasPermission: () => true });
  setActivePinia(createPinia());
  openAfterLoad.clear();
  uploading.value = 0;
  vi.mocked(api.fetchBizOptions).mockResolvedValue(structuredClone(options) as never);
  vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: structuredClone(detail), etag: 'e' } as never);
  vi.mocked(api.fetchLastPrices).mockResolvedValue({ same_supplier: [], others: [] });
  vi.mocked(api.newSubmitKey).mockReturnValue('k');
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = '';
});

describe('录订单', () => {
  it('新单带出唯一的购货单位、本人和今天', async () => {
    await open();
    await input('order-no').setValue('T1');
    vi.mocked(api.createBizOrder).mockResolvedValue({ data: detail, etag: 'e' } as never);
    await click('保存草稿');
    expect(vi.mocked(api.createBizOrder).mock.calls[0][0]).toMatchObject({
      buyer: 'b1',
      salesperson: 'e1',
      template_version: 't1'
    });
    expect(router.replace).toHaveBeenCalledWith({ name: 'biz-order-detail', params: { orderId: 'o1' } });
  });

  it('定金：填比例跟着总价变，填金额就固定；不限 20%、30%', async () => {
    await open({ orderId: 'o1' });
    expect(wrapper.find('[data-testid="percent"]').exists()).toBe(false);
    await wrapper.find('[data-testid="payment-sentence"]').trigger('click');
    await flushPromises();
    expect([input('percent').element.value, input('deposit').element.value]).toEqual(['20', '200']);
    const quantity = wrapper.find('input[aria-label="数量"]');
    await quantity.setValue('200');
    expect(input('deposit').element.value).toBe('400');
    await input('percent').setValue('50');
    await flushPromises();
    expect(input('deposit').element.value).toBe('1000');
    await quantity.setValue('100');
    expect(input('deposit').element.value).toBe('500');
    expect(wrapper.find('[data-testid="payment-preview"]').text()).toContain('定金500.00元，余款500.00元');
    await input('deposit').setValue('333');
    await flushPromises();
    await quantity.setValue('200');
    expect([input('percent').element.value, input('deposit').element.value]).toEqual(['16.65', '333']);
    vi.mocked(api.updateBizOrder).mockResolvedValue({ data: detail, etag: 'e2' } as never);
    await click('保存');
    expect(vi.mocked(api.updateBizOrder).mock.calls[0][1]).toMatchObject({
      deposit_overridden: true,
      deposit_amount: '333.00'
    });
  });

  it('数量填了文字标红，内容还在', async () => {
    await open({ orderId: 'o1' });
    const quantity = wrapper.find<HTMLInputElement>('input[aria-label="数量"]');
    await quantity.setValue('三百');
    await quantity.trigger('change');
    expect(quantity.element.value).toBe('三百');
    expect(wrapper.find('.is-wrong').exists()).toBe(true);
  });

  it('别人先改过时提示，填的内容不丢', async () => {
    await open({ orderId: 'o1' });
    await input('order-no').setValue('T2');
    vi.mocked(api.updateBizOrder).mockRejectedValue({ isAxiosError: true, response: { status: 412, data: {} } });
    await click('保存');
    expect(wrapper.find('[role="alert"]').text()).toContain('别人刚改过');
    expect(input('order-no').element.value).toBe('T2');
  });

  it('还差内容时列出来，不去生成', async () => {
    const problems = [{ field: 'delivery_on', message: '交期比签约日期还早，请核对年份。' }];
    vi.mocked(api.fetchBizOrder).mockResolvedValue({
      data: { ...structuredClone(detail), problems },
      etag: 'e'
    } as never);
    await open({ orderId: 'o1' });
    await act('生成合同');
    expect(wrapper.find('[data-testid="problems"]').text()).toContain('交期比签约日期还早');
    expect(api.generateBizContract).not.toHaveBeenCalled();
  });

  it('业务员：不选供应商，定好采购就交过去；采购没定先跳到采购', async () => {
    Object.assign(auth, {
      user: { is_superuser: false },
      hasPermission: (code: string) => !code.endsWith('follow_bizorder')
    });
    vi.mocked(api.createBizOrder).mockResolvedValue({
      data: { ...detail, supplier: null, people: { purchaser: { id: 'e2', name: '中台乙' } } },
      etag: 'e2'
    } as never);
    await open();
    await input('order-no').setValue('T1');
    expect(wrapper.text()).toContain('由采购来选');
    expect(wrapper.find('[aria-label="供货单位"]').exists()).toBe(false);
    await click('交给采购');
    expect(api.createBizOrder).not.toHaveBeenCalled();
    wrapper
      .findAllComponents({ name: 'ElSelect' })
      .find(item => item.props('ariaLabel') === '采购')!
      .vm.$emit('update:modelValue', 'e2');
    await flushPromises();
    await click('交给采购');
    expect(vi.mocked(api.createBizOrder).mock.calls[0][0]).toMatchObject({ purchaser: 'e2', supplier: null });
    expect(api.generateBizContract).not.toHaveBeenCalled();
    expect(router.replace).toHaveBeenCalledWith({ name: 'biz-order-detail', params: { orderId: 'o1' } });
  });

  it('没改过直接生成，改过先存；生成完留在这一页', async () => {
    await open({ orderId: 'o1' });
    const made = { ...structuredClone(detail), row: { ...detail.row, stage: 'TO_SIGN', stage_label: '待盖章' } };
    vi.mocked(api.generateBizContract).mockResolvedValue({ data: made, etag: 'e2' } as never);
    await act('生成合同');
    expect(api.updateBizOrder).not.toHaveBeenCalled();
    expect(api.generateBizContract).toHaveBeenCalledWith('o1', 'e');
    expect(wrapper.text()).toContain('待盖章');
    expect(router.replace).not.toHaveBeenCalled();
    await input('order-no').setValue('T2');
    vi.mocked(api.updateBizOrder).mockResolvedValue({ data: detail, etag: 'e3' } as never);
    await act('生成合同');
    expect(api.generateBizContract).toHaveBeenLastCalledWith('o1', 'e3');
  });

  it('办流程不动合同上正在改的；放弃修改就回到存过的', async () => {
    const active = {
      ...structuredClone(detail),
      allowed_actions: ['edit', 'submit_review'],
      contracts: [{ version_number: 1, signed: [] }]
    };
    const picture = { id: 'f1', name: '章.png', content_type: 'image/png', url: '/f1' };
    active.review = { ...active.review, files: [picture] as never };
    vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: active, etag: 'e' } as never);
    await open({ orderId: 'o1' });
    await input('order-no').setValue('T2');
    vi.mocked(api.sendSignedContract).mockResolvedValue({ data: active, etag: 'e2' } as never);
    await act('上传盖章合同');
    [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === '交经理审核')!.click();
    await flushPromises();
    expect(input('order-no').element.value).toBe('T2');
    vi.mocked(api.updateBizOrder).mockResolvedValue({ data: active, etag: 'e3' } as never);
    await click('保存');
    expect(vi.mocked(api.updateBizOrder).mock.calls[0][2]).toBe('e2');
    await input('order-no').setValue('T3');
    await click('放弃修改');
    expect(input('order-no').element.value).toBe('T1');
  });

  it('不能改的只看合同，没有保存', async () => {
    const seen = {
      ...structuredClone(detail),
      allowed_actions: [],
      buyer_name: '甲公司',
      attachments: [],
      paper: { clauses: [], footer: '', batches: [] }
    };
    vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: seen, etag: 'e' } as never);
    await open({ orderId: 'o1' });
    expect(wrapper.find('.contract-page').classes()).toContain('is-readonly');
    expect(wrapper.find('.contract-sheet').attributes('inert')).toBeDefined();
    expect(input('order-no').element.value).toBe('T1');
    expect(wrapper.findAll('button').some(item => item.text() === '保存')).toBe(false);
  });

  it('复制：光标在订单号，日期是今天，存成新单', async () => {
    vi.mocked(api.fetchBizOrderCopy).mockResolvedValue({
      ...structuredClone(content),
      order_no: '',
      signed_on: null,
      delivery_on: null
    } as never);
    await open({ sourceId: 'o1' });
    expect(document.activeElement).toBe(input('order-no').element);
    vi.mocked(api.createBizOrder).mockResolvedValue({ data: detail, etag: 'e' } as never);
    await click('保存草稿');
    expect(vi.mocked(api.createBizOrder).mock.calls[0][0]).toMatchObject({
      order_no: '',
      supplier: 's1',
      signed_on: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/)
    });
  });

  it('有格子不是数字、图片没传完时不保存', async () => {
    await open({ orderId: 'o1' });
    await wrapper.find('input[aria-label="数量"]').setValue('三百');
    await click('保存');
    expect(wrapper.find('[role="alert"]').text()).toContain('有 1 格填的不是数字');
    await wrapper.find('input[aria-label="数量"]').setValue('300');
    uploading.value = 1;
    await click('保存');
    expect(wrapper.find('[role="alert"]').text()).toContain('图片还在上传');
    expect(api.updateBizOrder).not.toHaveBeenCalled();
  });

  it('超时以后再存用同一个编号，不会多出一张', async () => {
    await open();
    await input('order-no').setValue('T1');
    vi.mocked(api.newSubmitKey).mockReturnValue('k2');
    vi.mocked(api.createBizOrder).mockRejectedValue({ isAxiosError: true });
    await click('保存草稿');
    await click('保存草稿');
    expect(vi.mocked(api.createBizOrder).mock.calls.map(call => call[1])).toEqual(['k', 'k']);
  });

  it('业务只列业务员，其他几个只列中台；选过的人不在名单里也显示名字', async () => {
    const people = { salesperson: null, purchaser: { id: 'gone', name: '离职的人' } };
    vi.mocked(api.fetchBizOrder).mockResolvedValue({
      data: { ...structuredClone(detail), purchaser: 'gone', people },
      etag: 'e'
    } as never);
    await open({ orderId: 'o1' });
    const names = (label: string) =>
      wrapper
        .findAllComponents({ name: 'ElSelect' })
        .find(item => item.props('ariaLabel') === label)!
        .findAllComponents({ name: 'ElOption' })
        .map(item => item.props('label'));
    expect(names('业务')).toEqual(['业务甲']);
    expect(names('验货员')).toEqual(['中台乙']);
    expect(names('跟单')).toEqual(['中台乙']);
    expect(wrapper.text()).not.toContain('工厂跟单');
    expect(names('采购')).toEqual(['离职的人', '中台乙']);
  });

  it('交期打字就认，分批时产品表里多出每批的数量', async () => {
    await open({ orderId: 'o1' });
    const printed = () => wrapper.find('[data-testid="delivery-text"]');
    const type = async (text: string) => {
      if (printed().exists()) await printed().trigger('click');
      await flushPromises();
      await input('delivery').setValue(text);
      await input('delivery').trigger('keydown', { key: 'Enter' });
      await flushPromises();
    };
    expect(printed().text()).toBe('2027年1月15日前完货。');
    expect(printed().classes()).toEqual(expect.arrayContaining(['is-red', 'is-big']));
    expect(input('delivery').exists()).toBe(false);
    await type('45天');
    expect(printed().text()).toContain('确认好唛头和样品起45天内完货');
    expect(wrapper.find('input[aria-label="哪天确认好的"]').exists()).toBe(true);
    await type('3月左右');
    expect(printed().text()).toBe('3月左右。');
    expect(wrapper.find<HTMLInputElement>('input[aria-label="按哪天提醒"]').element.value).toBe('2027-03-15');
    await type('分3批');
    expect(wrapper.findAll('input[aria-label$="批数量"]')).toHaveLength(3);
    expect(wrapper.find('[data-testid="gaps"]').text()).toContain('第1批交期');
    const first = wrapper.find<HTMLInputElement>('input[aria-label="第1批交期"]');
    for (const [typed, read] of [
      ['2027-01-20', '2027-01-20'],
      ['1.25', '2027-01-25'],
      ['看情况', '2027-01-25']
    ]) {
      await first.trigger('focus');
      await first.setValue(typed);
      await first.trigger('keydown', { key: 'Enter' });
      expect(first.element.value).toBe(read);
    }
    await type('2.20');
    expect(wrapper.findAll('input[aria-label$="批数量"]')).toHaveLength(0);
    expect(printed().text()).toBe('2027年2月20日前完货。');
  });

  it('包装方式点开能挑能写；条款能直接改，改过能改回去', async () => {
    await open({ orderId: 'o1' });
    const printed = () => wrapper.find('[data-testid="packing-text"]');
    expect(printed().text()).toBe('五层纸箱');
    await printed().trigger('click');
    await flushPromises();
    await wrapper.find('textarea[aria-label="包装方式"]').setValue('单个入袋，再入全盖纸箱');
    document.body.click();
    await wrapper.find('textarea[aria-label="包装方式"]').trigger('keydown', { key: 'Escape' });
    expect(printed().text()).toBe('单个入袋，再入全盖纸箱');
    const body = wrapper.find('[aria-label="包装的内容"]');
    expect(body.text()).toBe('，箱唛待定。');
    body.element.textContent = '，箱唛已给。';
    await body.trigger('input');
    vi.mocked(api.updateBizOrder).mockResolvedValue({ data: detail, etag: 'e2' } as never);
    await click('保存');
    const sent = vi.mocked(api.updateBizOrder).mock.calls[0][1] as typeof content;
    expect(sent.clauses[2]).toMatchObject({ body: '[[红大:{包装}]]，箱唛已给。', fill: '单个入袋，再入全盖纸箱' });
    expect(wrapper.text()).not.toContain('这条改过');
    body.element.textContent = '，改一下。';
    await body.trigger('input');
    expect(wrapper.text()).toContain('这条改过');
    await click('改回原样');
    expect(wrapper.find('[aria-label="包装的内容"]').text()).toBe('，箱唛待定。');
    await printed().trigger('click');
    await flushPromises();
    const choice = [...document.querySelectorAll<HTMLButtonElement>('.phrase-popper button')];
    expect(choice.map(item => item.textContent?.trim())).toEqual(['五层纸箱', '全盖纸箱']);
    choice[1].click();
    await flushPromises();
    expect(printed().text()).toBe('全盖纸箱');
  });

  it('旧单子照它那一版条款：付款照样是一句话，没改过的不算改过', async () => {
    const old = structuredClone(detail);
    old.template_version = 't0';
    old.template_outdated = true;
    old.template.payment_sentences.D20_ON_DELIVERY.taxed = '旧版付款句子。';
    old.clauses[3].body = '{付款方式}旧版。';
    old.template.clauses[3].body = '{付款方式}旧版。';
    vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: old, etag: 'e' } as never);
    await open({ orderId: 'o1' });
    expect(wrapper.find('[data-testid="payment-sentence"]').text()).toBe('旧版付款句子。');
    expect(wrapper.text()).not.toContain('这条改过');
    await click('条款有新的一版，换成新的');
    expect(wrapper.find('[data-testid="payment-sentence"]').text()).toBe('20%定金，余款发货前付清。');
  });

  it('什么都没填：点保存、点预览都不存，说清楚先填什么', async () => {
    await open();
    await click('保存并预览');
    await click('保存草稿');
    expect(api.createBizOrder).not.toHaveBeenCalled();
    expect(wrapper.find('[role="alert"]').text()).toContain('还没填内容');
    await input('order-no').setValue('T9');
    vi.mocked(api.createBizOrder).mockResolvedValue({ data: detail, etag: 'e1' } as never);
    await click('保存草稿');
    expect(api.createBizOrder).toHaveBeenCalledTimes(1);
  });

  it('没填的空有记号，底部点一下就跳过去；还有空时点生成不提交', async () => {
    await open();
    const cell = () => wrapper.find('[data-blank="order_no"]');
    expect(cell().classes()).toContain('is-blank');
    await click('品名');
    expect(document.activeElement?.getAttribute('aria-label')).toBe('品名');
    await click('生成合同');
    expect(document.activeElement).toBe(input('order-no').element);
    expect(api.createBizOrder).not.toHaveBeenCalled();
    await input('order-no').setValue('T9');
    expect(cell().classes()).not.toContain('is-blank');
  });

  it('像 Excel：回车去下一行，最后一行回车加一个颜色', async () => {
    await open({ orderId: 'o1' });
    const quantities = () => wrapper.findAll('input[aria-label="数量"]');
    await quantities()[0].trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(quantities()).toHaveLength(2);
    expect(document.activeElement).toBe(quantities()[1].element);
    expect(wrapper.find('[data-testid="gaps"]').exists()).toBe(false);
    await quantities()[1].trigger('keydown', { key: 'ArrowUp' });
    expect(document.activeElement).toBe(quantities()[0].element);
    vi.mocked(api.updateBizOrder).mockResolvedValue({ data: detail, etag: 'e2' } as never);
    await click('保存');
    const saved = vi.mocked(api.updateBizOrder).mock.calls[0][1] as { products: { lines: unknown[] }[] };
    expect(saved.products[0].lines).toHaveLength(1);
  });
});
