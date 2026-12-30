import { mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { OrderDetail } from '@/types/businessPurchasing';
import type { StepKey } from './flow';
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
    steps: { supplier: { state: 'supplier' in changes ? 'now' : 'done' } },
    ...changes
  }) as unknown as OrderDetail;

let wrapper: ReturnType<typeof mount<typeof FlowSlip>>;
function open(only: StepKey, changes: object = {}) {
  wrapper = mount(FlowSlip, {
    props: { order: order(changes), busy: '', only },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
}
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
  open('supplier', { status: 'DRAFT', supplier: null, supplier_name: '', contracts: [] });
  expect(wrapper.text()).toContain('等采购丙选');
  expect(wrapper.findAll('button')).toHaveLength(0);
});

it('业务员看得到走到哪、谁办的，下载不了合同', () => {
  open('contract');
  expect(wrapper.text()).toContain('第 1 版');
  expect(wrapper.findAll('button')).toHaveLength(0);
  wrapper.unmount();
  open('contract', { allowed_actions: ['download'] });
  expect(wrapper.findAll('button').map(item => item.text())).toEqual(['PDF', 'Excel']);
});
