import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { BizOptions, Sample } from '@/types/businessPurchasing';
import SampleDialog from './sample-dialog.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));

const options = {
  suppliers: [{ id: 's1', full_name: '一号工厂', short_name: '一号', pinyin: 'yh', is_disabled: false }],
  employees: [{ id: 'e1', name: '业务甲', alias: '', pinyin: 'ywj', jobs: ['salesperson'] }],
  me: 'e1'
} as unknown as BizOptions;
const sample = (changes: object = {}) =>
  ({
    id: 'y1',
    etag: 'e',
    sample_no: 'YS1',
    name: '躺椅',
    quantity: 2,
    supplier: 's1',
    has_account: true,
    people: { purchaser: null, salesperson: { id: 'e1', name: '业务甲' } },
    fee: '300.00',
    fee_paid_on: null,
    ordered_on: null,
    due_on: null,
    is_ordered: null,
    refund: '',
    refunded_on: null,
    offset_order: null,
    remark: '',
    model_no: '',
    coating: '',
    packing: '',
    specification: '',
    print_note: '',
    images: [],
    payment_status: '',
    payment_label: '',
    allowed_actions: ['edit', 'delete', 'apply'],
    ...changes
  }) as unknown as Sample;

let wrapper: ReturnType<typeof mount<typeof SampleDialog>>;
async function open(id = '') {
  wrapper = mount(SampleDialog, { props: { options }, attachTo: document.body, global: { plugins: [ElementPlus] } });
  await (wrapper.vm as unknown as { open: (id?: string) => Promise<void> }).open(id);
  await flushPromises();
}
const field = (label: string) =>
  document.querySelector<HTMLInputElement>(`input[aria-label="${label}"], textarea[aria-label="${label}"]`)!;
const fill = async (label: string, value: string) => {
  field(label).value = value;
  field(label).dispatchEvent(new Event('input'));
  await flushPromises();
};
const press = async (text: string) => {
  [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === text)!.click();
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.newSubmitKey).mockReturnValue('key');
  vi.mocked(api.fetchOffsetOrders).mockResolvedValue([{ id: 'o1', order_no: 'T1', product_name: '折叠椅' }]);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('样品单', () => {
  it('新建：自己是业务就带上自己，没填编号不提交', async () => {
    await open();
    await press('保存');
    expect(document.body.textContent).toContain('请填写样品单编号');
    await fill('样品单编号', 'YS1');
    await fill('样品名称', '躺椅');
    await fill('样品费', '0');
    vi.mocked(api.createBizSample).mockResolvedValue(sample());
    await press('保存');
    const [body, key] = vi.mocked(api.createBizSample).mock.calls[0];
    expect(key).toBe('key');
    expect(body).toMatchObject({ sample_no: 'YS1', salesperson: 'e1', quantity: 1, fee: 0, offset_order: null });
  });

  it('申请样品费前先存一遍，金额不能改', async () => {
    vi.mocked(api.fetchBizSample).mockResolvedValue(sample());
    await open('y1');
    await fill('样品费', '280');
    vi.mocked(api.updateBizSample).mockResolvedValue(sample({ fee: '280.00' }));
    await press('申请样品费');
    expect(document.querySelector('[aria-label="付款申请"]')?.textContent).toMatch(/申请金额.*280\.00/s);
    expect(document.querySelector('[aria-label="申请金额"]')).toBeNull();
    vi.mocked(api.applySampleFee).mockResolvedValue(
      sample({ payment_status: 'APPROVED', payment_label: '等付款', robot_error: '连不上钉钉' })
    );
    await press('提交申请');
    expect(api.applySampleFee).toHaveBeenCalledWith('y1', { note: '', account: null }, 'key');
    const state = document.querySelector('[data-testid="fee-state"]')!.textContent;
    expect(state).toContain('等付款');
    expect(state).toContain('没发到钉钉群：连不上钉钉');
    expect(state).not.toContain('不用付');
    expect(field('样品费').disabled).toBe(true);
  });

  it('付过样品费才出现返还；没付的不出现', async () => {
    vi.mocked(api.fetchBizSample).mockResolvedValue(sample());
    await open('y1');
    expect(document.querySelector('[aria-label="样品费返还"]')).toBeNull();
    expect(api.fetchOffsetOrders).not.toHaveBeenCalled();
    wrapper.unmount();
    vi.mocked(api.fetchBizSample).mockResolvedValue(
      sample({
        fee_paid_on: '2026-12-29',
        payment_status: 'PAID',
        refund: 'OFFSET',
        offset_order: { id: 'o1', order_no: 'T1' }
      })
    );
    await open('y1');
    expect(document.body.textContent).toContain('2026-12-29 付了 300.00');
    expect(document.querySelector('[aria-label="抵哪张订单"]')).not.toBeNull();
  });
});
