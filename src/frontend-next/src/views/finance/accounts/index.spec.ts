import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createFinanceAccount,
  deleteFinanceAccount,
  fetchFinanceAccount,
  fetchFinanceAccounts,
  updateFinanceAccount
} from '@/api/financeAccounts';
import type { FinanceAccount, FinanceAccountPage } from '@/types/financeAccounts';
import { button, click, findButton, mountFinance, rowActions, runRowAction } from '../shared/spec-support';
import FinanceAccounts from './index.vue';

const state = vi.hoisted(() => ({ allowed: true }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: false }, hasPermission: () => state.allowed })
}));
vi.mock('@/api/financeAccounts', () => ({
  fetchFinanceAccounts: vi.fn(),
  fetchFinanceAccount: vi.fn(),
  createFinanceAccount: vi.fn(),
  updateFinanceAccount: vi.fn(),
  deleteFinanceAccount: vi.fn()
}));
vi.mock('@/api/referenceData', () => ({
  fetchMasterDataList: vi.fn().mockResolvedValue({
    data: [{ id: 'currency', code: 'CNY', chinese_name: '人民币' }],
    meta: { total: 1 }
  })
}));

const account: FinanceAccount = {
  id: 'account',
  code: 'ZH-TEST',
  account_type: '银行账户',
  category: '基本户',
  name: '合成账户',
  account_number: '0000000000000000101',
  currency_id: 'currency',
  currency_code: 'CNY',
  currency_name: '人民币',
  status: 'ACTIVE',
  etag: '"v1"',
  can_delete: true,
  delete_block_reason: null,
  created_at: '',
  updated_at: ''
};
const result = (data = [account]): FinanceAccountPage => ({
  data,
  meta: { page: 1, page_size: 50, total: data.length, total_pages: 1 }
});

let wrapper: VueWrapper;
const open = async (immediate = false) => {
  wrapper = (await mountFinance(FinanceAccounts, { immediate })).wrapper;
};

beforeEach(() => {
  vi.clearAllMocks();
  state.allowed = true;
  vi.mocked(fetchFinanceAccounts).mockResolvedValue(result());
  vi.mocked(fetchFinanceAccount).mockResolvedValue(account);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

describe('公司账户', () => {
  it('七列与完整文本账号；筛选条件原样传给接口', async () => {
    await open();
    expect(wrapper.findAll('thead th').map(cell => cell.text())).toEqual([
      '账户类型',
      '账户编码',
      '账户类别',
      '账户名称',
      '账户账号',
      '账户状态',
      '币种',
      '操作'
    ]);
    expect(wrapper.text()).toContain(account.account_number);
    expect(findButton(wrapper, '新增账户')).toBeTruthy();
    expect(fetchFinanceAccounts).toHaveBeenCalledWith({ page: 1, page_size: 50, q: '' }, expect.any(AbortSignal));
    await wrapper.get('.list-search input').setValue('完整账号');
    await wrapper.get('form.list-filters').trigger('submit');
    await flushPromises();
    expect(fetchFinanceAccounts).toHaveBeenLastCalledWith(
      { page: 1, page_size: 50, q: '完整账号' },
      expect.any(AbortSignal)
    );
  });

  it('刷新失败保留结果，初始失败区别空列表', async () => {
    await open();
    vi.mocked(fetchFinanceAccounts).mockRejectedValueOnce(new Error('网络失败'));
    await click(wrapper, '刷新');
    expect(wrapper.text()).toContain('刷新失败，保留上次结果');
    expect(wrapper.text()).toContain(account.account_number);
    wrapper.unmount();
    vi.mocked(fetchFinanceAccounts).mockRejectedValueOnce(new Error('首次失败'));
    await open();
    expect(wrapper.text()).toContain('首次失败');
    expect(wrapper.text()).not.toContain('暂无公司账户');
  });

  it('忽略旧请求，不让迟到响应覆盖当前搜索', async () => {
    let finish!: (value: FinanceAccountPage) => void;
    vi.mocked(fetchFinanceAccounts).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    await open(true);
    await wrapper.get('form.list-filters').trigger('submit');
    await flushPromises();
    finish(result([{ ...account, name: '过期结果' }]));
    await flushPromises();
    expect(wrapper.text()).not.toContain('过期结果');
    expect(wrapper.text()).toContain(account.name);
  });

  it('无权时不发账户请求、不展示新增和业务数据', async () => {
    state.allowed = false;
    await open();
    expect(fetchFinanceAccounts).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('没有公司账户查看权限');
    expect(wrapper.text()).not.toContain('新增账户');
  });

  it('接口回报无权时清空数据并提示联系管理员', async () => {
    await open();
    vi.mocked(fetchFinanceAccounts).mockRejectedValueOnce(
      new AxiosError('forbidden', undefined, undefined, undefined, { status: 403, data: {} } as never)
    );
    await click(wrapper, '刷新');
    expect(wrapper.text()).toContain('没有公司账户查看权限');
    expect(wrapper.text()).not.toContain(account.account_number);
  });

  it('新增失败保留输入；超时重试使用相同键和原始体', async () => {
    await open();
    await click(wrapper, '新增账户');
    const input = (label: string) => wrapper.get(`.dialog-test input[aria-label="${label}"]`);
    await input('账户类型').setValue('银行账户');
    await input('账户类别').setValue('基本户');
    await input('账户名称').setValue('待保存账户');
    await input('账户账号').setValue('0000000000000000101');
    const selects = wrapper.get('.dialog-test').findAllComponents({ name: 'ElSelect' });
    selects.at(-1)!.vm.$emit('update:modelValue', 'currency');
    await flushPromises();
    let rejectSubmission!: (error: AxiosError) => void;
    vi.mocked(createFinanceAccount).mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          rejectSubmission = reject;
        })
    );
    await Promise.all([button(wrapper, '保存账户').trigger('click'), button(wrapper, '保存账户').trigger('click')]);
    await flushPromises();
    expect(createFinanceAccount).toHaveBeenCalledTimes(1);
    expect(button(wrapper, '保存账户').classes()).toContain('is-loading');
    rejectSubmission(new AxiosError('timeout'));
    await flushPromises();
    expect(wrapper.text()).toContain('提交结果尚未确认');
    vi.mocked(createFinanceAccount).mockResolvedValueOnce(account);
    await click(wrapper, '重试原提交');
    expect(createFinanceAccount).toHaveBeenCalledTimes(2);
    expect(vi.mocked(createFinanceAccount).mock.calls[0]).toEqual(vi.mocked(createFinanceAccount).mock.calls[1]);
  });

  it('版本冲突时比较最新版本，保留输入并改用新版本号保存', async () => {
    await open();
    await runRowAction(wrapper, 'edit');
    await wrapper.get('.dialog-test input[aria-label="账户名称"]').setValue('改过的名称');
    vi.mocked(updateFinanceAccount).mockRejectedValueOnce(
      new AxiosError('conflict', undefined, undefined, undefined, {
        status: 412,
        data: { error: { message: '账户已被修改' } }
      } as never)
    );
    await click(wrapper, '保存账户');
    expect(updateFinanceAccount).toHaveBeenLastCalledWith(
      'account',
      expect.objectContaining({ name: '改过的名称' }),
      '"v1"'
    );
    expect(wrapper.text()).toContain('账户已被修改');
    vi.mocked(fetchFinanceAccount).mockResolvedValueOnce({ ...account, etag: '"v2"' });
    await click(wrapper, '查看最新版本并比较');
    await click(wrapper, '已比较，保留当前输入继续修改');
    vi.mocked(updateFinanceAccount).mockResolvedValueOnce(account);
    await click(wrapper, '保存账户');
    expect(updateFinanceAccount).toHaveBeenLastCalledWith(
      'account',
      expect.objectContaining({ name: '改过的名称' }),
      '"v2"'
    );
  });

  it('已引用账户不可删除；可删除的先确认再带版本号提交', async () => {
    vi.mocked(fetchFinanceAccounts).mockResolvedValue(
      result([account, { ...account, id: 'used', can_delete: false, delete_block_reason: '已有收款引用' }])
    );
    await open();
    expect(rowActions(wrapper, 1).at(-1)).toMatchObject({
      label: '已引用，不可删除',
      disabled: true,
      title: '已有收款引用'
    });
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await runRowAction(wrapper, 'delete');
    expect(deleteFinanceAccount).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await runRowAction(wrapper, 'delete');
    expect(deleteFinanceAccount).toHaveBeenCalledWith('account', '"v1"');
  });
});
