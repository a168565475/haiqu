import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail } from '@/types/businessPurchasing';
import ContractCheck from './contract-check.vue';

vi.mock('@/api/businessPurchasing');

const picture = { id: 'f1', name: '章.png', content_type: 'image/png', url: '/f1' };
const review = {
  status: '',
  files: [] as object[],
  sent_by: '',
  sent_at: null as string | null,
  by: '',
  at: null as string | null,
  reason: '',
  reviewers: ['经理一']
};
const sent = { ...review, status: 'PENDING', files: [picture], sent_by: '采购丙', sent_at: '2026-12-30T03:00:00Z' };
const order = (changes: object = {}) =>
  ({
    id: 'o1',
    order_no: 'T1',
    imported_from: '',
    signed_on: '2026-12-30',
    buyer_name: '甲公司',
    supplier_name: '一号工厂',
    people: { purchaser: { id: 'e2', name: '采购丙' } },
    products: [
      {
        name: '折叠椅',
        lines: [
          { quantity: 300, amount: '3000.00' },
          { quantity: 200, amount: '2001.00' }
        ]
      }
    ],
    totals: { quantity: 500, cartons: '0', amount: '5001.00' },
    delivery_label: '2027年1月28日前完货。',
    payment_term: 'D20_ON_DELIVERY',
    row: { payment_label: '20% 定金' },
    review,
    allowed_actions: [],
    ...changes
  }) as unknown as OrderDetail;

let wrapper: ReturnType<typeof mount<typeof ContractCheck>>;
async function open(changes: object = {}) {
  wrapper = mount(ContractCheck, {
    props: { order: order(changes), etag: 'e' },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
  wrapper.vm.open();
  await flushPromises();
}
const buttons = () =>
  [...document.querySelectorAll('.app-window-dialog__footer button')].map(item => item.textContent?.trim());
const press = async (text: string) => {
  [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === text)!.click();
  await flushPromises();
};
const body = () => document.body.textContent;
const signs = () => [...document.querySelectorAll('[aria-label="签批"] li')].map(item => item.textContent);

beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

it('没传图不能交；传了交上去', async () => {
  await open({ allowed_actions: ['submit_review'] });
  await press('交经理审核');
  expect(body()).toContain('先传供应商盖过章的合同图片');
  expect(api.sendSignedContract).not.toHaveBeenCalled();
  vi.mocked(api.uploadBizFile).mockResolvedValue(picture);
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(input, 'files', { value: [new File(['x'], '章.png', { type: 'image/png' })] });
  input.dispatchEvent(new Event('change'));
  await flushPromises();
  vi.mocked(api.sendSignedContract).mockResolvedValue({ data: order(), etag: 'e2' });
  await press('交经理审核');
  expect(api.sendSignedContract).toHaveBeenCalledWith('o1', ['f1'], 'e');
  expect(wrapper.emitted('changed')).toHaveLength(1);
});

it('经理对着订单看：通过，或者写原因退回', async () => {
  await open({ review: sent, allowed_actions: ['review_approve', 'review_reject'] });
  expect(body()).toContain('折叠椅5005,001.00');
  expect(signs()).toEqual(['上传采购丙已交审核12-30 11:00', '审核经理一等审核']);
  await press('退回');
  await press('确认退回');
  expect(body()).toContain('请填写退回的原因');
  expect(api.reviewContract).not.toHaveBeenCalled();
  const field = document.querySelector<HTMLTextAreaElement>('textarea[aria-label="退回原因"]')!;
  field.value = '章不清楚';
  field.dispatchEvent(new Event('input'));
  await flushPromises();
  vi.mocked(api.reviewContract).mockResolvedValue({ data: order(), etag: 'e2' });
  await press('确认退回');
  expect(api.reviewContract).toHaveBeenLastCalledWith('o1', 'e', '章不清楚');
  wrapper.vm.open();
  await flushPromises();
  await press('通过');
  expect(api.reviewContract).toHaveBeenLastCalledWith('o1', 'e');
});

it('退回的原因看得到；没轮到自己的只能看', async () => {
  await open({ review: { ...sent, status: 'REJECTED', by: '经理一', at: '2026-12-30T04:00:00Z', reason: '章不清楚' } });
  expect(body()).toContain('章不清楚');
  expect(signs()[1]).toBe('审核经理一退回12-30 12:00');
  expect(buttons()).toEqual(['关闭']);
  wrapper.unmount();
  document.body.innerHTML = '';
  await open();
  expect(body()).toContain('等采购丙传盖章合同');
});

it('交上去还没审的能换图片，取消就恢复', async () => {
  await open({ review: sent, allowed_actions: ['submit_review'] });
  expect(buttons()).toEqual(['换图片', '关闭']);
  await press('换图片');
  document.querySelector<HTMLButtonElement>('[aria-label="去掉 章.png"]')!.click();
  await flushPromises();
  expect(body()).toContain('点这里选图片');
  await press('取消');
  expect(document.querySelector('[aria-label="放大"]')).not.toBeNull();
});
