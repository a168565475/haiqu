import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElDropdown, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail } from '@/types/businessPurchasing';
import { openAfterLoad } from '../../shared/open-after-load';
import RowActions from './row-actions.vue';

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => router }));
vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));

const STEPS = ['supplier', 'contract', 'signed', 'review', 'pay', 'ship', 'invoice'];
const order = (changes: object = {}) =>
  ({
    id: 'o1',
    order_no: 'T1',
    status: 'ACTIVE',
    supplier: 's1',
    imported_from: '',
    deposit_amount: null,
    taxed: true,
    contracts: [{ version_number: 1, signed: [] }],
    contract_outdated: false,
    review: { status: 'PENDING', files: [], reviewers: [] },
    people: {},
    money: { available: '0', paid: '0' },
    payments: [],
    shipments: [],
    problems: [],
    unfinished: [],
    steps: Object.fromEntries(STEPS.map(key => [key, { state: 'done', note: '', percent: null, late: false }])),
    allowed_actions: ['record', 'cancel', 'complete', 'download'],
    ...changes
  }) as unknown as OrderDetail;

let wrapper: ReturnType<typeof mount<typeof RowActions>>;
async function open(changes: object = {}) {
  vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: order(changes), etag: 'e' });
  wrapper = mount(RowActions, {
    props: { id: 'o1', orderNo: 'T1' },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
  expect(api.fetchBizOrder).not.toHaveBeenCalled();
  wrapper.findComponent(ElDropdown).vm.$emit('visible-change', true);
  await wrapper.find('button').trigger('click');
  await vi.waitFor(() => expect(items().length).toBeGreaterThan(1));
}
const items = () => [...document.querySelectorAll<HTMLElement>('.el-dropdown-menu__item')];
const pick = async (label: string) => {
  items()
    .find(item => item.textContent?.trim() === label)!
    .click();
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  openAfterLoad.clear();
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

it('点开才去读，列的和详情页一样，另加复制、删除', async () => {
  await open();
  expect(items().map(item => item.textContent?.trim())).toEqual([
    '登记出货',
    '登记发票',
    '扣款、加款',
    '下载合同 PDF',
    '下载合同 Excel',
    '完成订单',
    '取消订单',
    '复制',
    '删除'
  ]);
});

it('列表上直接办完，刷新列表', async () => {
  await open();
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  vi.mocked(api.changeBizOrder).mockResolvedValue({ data: order({ status: 'COMPLETED' }), etag: 'e2' });
  await pick('完成订单');
  expect(api.changeBizOrder).toHaveBeenCalledWith('o1', 'complete', { reason: '', etag: 'e' });
  expect(wrapper.emitted('changed')).toHaveLength(1);
});

it('选供应商去详情页那一格；生成合同差内容的去看差什么，不差的直接生成', async () => {
  const draft = { status: 'DRAFT', contracts: [], review: { status: '', files: [], reviewers: [] } };
  await open({ ...draft, supplier: null, allowed_actions: ['choose_supplier'] });
  await pick('选供应商');
  expect(openAfterLoad.get('o1')).toBe('supplier');
  wrapper.unmount();
  document.body.innerHTML = '';
  vi.clearAllMocks();
  await open({ ...draft, allowed_actions: ['generate'], problems: [{ field: 'x', message: '差一样' }] });
  await pick('生成合同');
  expect(api.generateBizContract).not.toHaveBeenCalled();
  expect(openAfterLoad.get('o1')).toBe('check');
  expect(router.push).toHaveBeenCalledWith({ name: 'biz-order-detail', params: { orderId: 'o1' } });
  wrapper.unmount();
  document.body.innerHTML = '';
  vi.clearAllMocks();
  await open({ ...draft, allowed_actions: ['generate'] });
  vi.mocked(api.generateBizContract).mockResolvedValue({ data: order(), etag: 'e2' });
  await pick('生成合同');
  expect(api.generateBizContract).toHaveBeenCalledWith('o1', 'e');
  expect(wrapper.emitted('changed')).toHaveLength(1);
});
