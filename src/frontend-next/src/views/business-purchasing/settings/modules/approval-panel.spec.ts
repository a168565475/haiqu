import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElSelect } from 'element-plus';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { ApprovalSetting } from '@/types/businessPurchasing';
import ApprovalPanel from './approval-panel.vue';
import { fieldRows } from './approval-rows';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: vi.fn() }));

const field = (key: string, name: string, component: string, changes = {}) => ({
  key,
  name,
  component,
  required: true,
  options: [],
  fillable: true,
  ...changes
});
const setting = (changes: Partial<ApprovalSetting> = {}): ApprovalSetting => ({
  enabled: false,
  client_id: 'ding',
  configured: true,
  process_code: 'PROC-1',
  form_name: '付款申请',
  fields: [
    field('f1', '合同编号', 'TextField'),
    field('f2', '类型', 'DDSelectField', { options: ['预付款', '货款'] }),
    field('f3', '附件', 'DDAttachment', { required: false, fillable: false }),
    field('t1', '明细', 'TableField', { children: [field('c1', '收款人', 'TextField')] })
  ],
  mapping: { f1: { source: 'order_no' }, f2: { source: 'by_kind', choices: {} } },
  problems: ['“类型”还没填完。'],
  sources: [{ key: 'order_no', label: '订单编号' }],
  allowed: { TextField: ['order_no', 'fixed'], DDSelectField: ['fixed', 'by_kind', 'by_buyer'] },
  people: [{ employee_id: 'e1', name: '业务甲', mobile: '13800001111', found: true }],
  failure: null,
  ...changes
});

async function open(data = setting()) {
  vi.mocked(api.fetchApprovalForm).mockResolvedValue(data);
  const wrapper = mount(ApprovalPanel, {
    props: { everyone: [{ id: 'e1', name: '业务甲', pinyin: 'ywj' }], buyers: [] },
    global: { plugins: [ElementPlus] }
  });
  await flushPromises();
  const press = async (text: string) => {
    await wrapper
      .findAll('button')
      .find(item => item.text() === text)!
      .trigger('click');
    await flushPromises();
  };
  const pick = async (label: string, value: string) => {
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.props('ariaLabel') === label)!
      .vm.$emit('update:modelValue', value);
    await flushPromises();
  };
  return { wrapper, press, pick };
}

beforeEach(() => vi.clearAllMocks());

it('表格里的格子一行一个', () => {
  expect(fieldRows(setting().fields).map(row => row.key)).toEqual(['f1', 'f2', 'f3', 't1/c1']);
});

it('定金和尾款分开选；填不了的格子说清楚；差什么写出来', async () => {
  const { wrapper, press, pick } = await open();
  expect(wrapper.text()).toContain('这种格子 ERP 填不了');
  expect(wrapper.text()).toContain('“类型”还没填完。');
  await pick('类型定金选', '预付款');
  await pick('类型尾款选', '货款');
  vi.mocked(api.saveApprovalForm).mockResolvedValue(setting({ problems: [] }));
  await press('保存');
  expect(vi.mocked(api.saveApprovalForm).mock.calls[0][0]).toEqual({
    enabled: false,
    client_id: 'ding',
    secret: '',
    process_code: 'PROC-1',
    mapping: { f1: { source: 'order_no' }, f2: { source: 'by_kind', choices: { DEPOSIT: '预付款', BALANCE: '货款' } } }
  });
});

it('没存成，开关退回去', async () => {
  const { wrapper, press } = await open();
  vi.spyOn(ElMessage, 'error').mockReturnValue({} as never);
  await wrapper.find('input[aria-label="走钉钉审批"]').trigger('change');
  await wrapper.find('.el-switch').trigger('click');
  vi.mocked(api.saveApprovalForm).mockRejectedValue(new Error('x'));
  await press('保存');
  expect(vi.mocked(api.saveApprovalForm)).toHaveBeenCalled();
  expect(wrapper.find('.el-switch').classes()).not.toContain('is-checked');
});

it('还没连上的，不给读审批单', async () => {
  const { wrapper } = await open(setting({ configured: false, fields: [], mapping: {}, problems: [] }));
  expect(wrapper.text()).not.toContain('读取审批单');
});

it('人员没核对上的，说是谁', async () => {
  const { press } = await open();
  const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never);
  vi.mocked(api.saveApprovalPeople).mockResolvedValue({ ...setting(), missing: ['业务甲：钉钉里没有这个手机号'] });
  await press('保存人员');
  expect(api.saveApprovalPeople).toHaveBeenCalledWith([{ employee_id: 'e1', mobile: '13800001111' }]);
  expect(JSON.stringify(warn.mock.calls)).toContain('业务甲');
});

it('从钉钉读人：对上的不用填手机号，没对上的说是谁', async () => {
  const { wrapper, press } = await open(setting({ people: [] }));
  const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never);
  const people = [{ employee_id: 'e1', name: '业务甲', mobile: '', found: true }];
  vi.mocked(api.readApprovalPeople).mockResolvedValue({
    ...setting({ people }),
    missing: ['业务乙：钉钉里没有这个名字']
  });
  await press('从钉钉读取');
  expect(JSON.stringify(warn.mock.calls)).toContain('业务乙');
  expect(wrapper.text()).toContain('不用填');
  vi.mocked(api.saveApprovalPeople).mockResolvedValue({ ...setting({ people }), missing: [] });
  await press('保存人员');
  expect(api.saveApprovalPeople).toHaveBeenCalledWith([{ employee_id: 'e1', mobile: '' }]);
});
