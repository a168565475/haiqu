import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail } from '@/types/businessPurchasing';
import { flowSteps } from './flow';
import FlowSlip from './flow-slip.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: vi.fn() }));

const review = {
  status: '',
  label: '',
  files: [],
  sent_by: '',
  sent_at: null,
  by: '',
  at: null,
  reason: '',
  reviewers: ['经理一', '经理二']
};
const picture = { id: 'f1', name: '章.png', content_type: 'image/png', url: '/f1' };
const version = { version_number: 1, created_at: '2026-12-30T02:00:00Z', created_by: '采购丙', signed: [] };
const order = (changes: object = {}) =>
  ({
    id: 'o1',
    order_no: 'T1',
    status: 'ACTIVE',
    supplier: 's1',
    supplier_name: '一号工厂',
    created_by: '业务甲',
    created_at: '2026-12-30T01:00:00Z',
    people: { purchaser: { id: 'e2', name: '采购丙' } },
    contracts: [version],
    contract_outdated: false,
    review,
    allowed_actions: [],
    ...changes
  }) as unknown as OrderDetail;

let wrapper: ReturnType<typeof mount<typeof FlowSlip>>;
function open(changes: object = {}) {
  wrapper = mount(FlowSlip, {
    props: { order: order(changes), etag: 'e', busy: '' },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
}
const press = async (text: string) => {
  await wrapper
    .findAll('button')
    .find(item => item.text() === text)!
    .trigger('click');
  await flushPromises();
};
const states = (changes: object) => flowSteps(order(changes)).map(step => step.state);

beforeEach(() => vi.clearAllMocks());
afterEach(() => wrapper?.unmount());

it('轮到哪一步', () => {
  const at = (status: string) => ({ review: { ...review, status } });
  expect(states({ status: 'DRAFT', supplier: null, contracts: [] })).toEqual([
    'done',
    'now',
    'later',
    'later',
    'later'
  ]);
  expect(states({ contract_outdated: true, ...at('APPROVED') })).toEqual(['done', 'done', 'now', 'later', 'later']);
  expect(states(at('REJECTED'))).toEqual(['done', 'done', 'done', 'now', 'later']);
  expect(states(at('PENDING'))).toEqual(['done', 'done', 'done', 'done', 'now']);
  expect(states(at('APPROVED'))).toEqual(['done', 'done', 'done', 'done', 'done']);
  expect(states({ status: 'CANCELLED' })).not.toContain('now');
});

it('不归自己办的，写着在等谁', () => {
  open({ status: 'DRAFT', supplier: null, supplier_name: '', contracts: [] });
  expect(wrapper.find('[aria-current="step"]').text()).toContain('等采购丙选');
  expect(wrapper.findAll('button')).toHaveLength(0);
});

it('没传图不能交；传了交上去', async () => {
  open({ allowed_actions: ['submit_review'] });
  await press('交经理审核');
  expect(api.sendSignedContract).not.toHaveBeenCalled();
  await wrapper.setProps({
    order: order({ allowed_actions: ['submit_review'], review: { ...review, files: [picture] } })
  });
  vi.mocked(api.sendSignedContract).mockResolvedValue({ data: order(), etag: 'e2' });
  await press('交经理审核');
  expect(api.sendSignedContract).toHaveBeenCalledWith('o1', ['f1'], 'e');
  expect(wrapper.emitted('changed')).toHaveLength(1);
});

it('经理：通过，或者写原因退回', async () => {
  open({
    allowed_actions: ['review_approve', 'review_reject'],
    review: { ...review, status: 'PENDING', files: [picture], sent_by: '采购丙', sent_at: '2026-12-30T03:00:00Z' }
  });
  vi.mocked(api.reviewContract).mockResolvedValue({ data: order(), etag: 'e2' });
  await press('通过');
  expect(api.reviewContract).toHaveBeenLastCalledWith('o1', 'e');
  vi.spyOn(ElMessageBox, 'prompt').mockResolvedValue({ value: '章不清楚' } as never);
  await press('退回');
  expect(api.reviewContract).toHaveBeenLastCalledWith('o1', 'e', '章不清楚');
});

it('退回的原因写在盖章那一行', () => {
  open({ review: { ...review, status: 'REJECTED', by: '经理一', reason: '章不清楚' } });
  expect(wrapper.find('[aria-current="step"]').text()).toContain('经理一退回：章不清楚');
});
