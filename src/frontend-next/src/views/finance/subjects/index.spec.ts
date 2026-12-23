import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createFinanceSubject,
  fetchFinanceSubject,
  fetchFinanceSubjects,
  fetchSubjectTree,
  updateFinanceSubject
} from '@/api/financeSubjects';
import type { FinanceSubject, FinanceSubjectPage } from '@/types/financeSubjects';
import { button, click, mountFinance, runRowAction } from '../shared/spec-support';
import FinanceSubjects from './index.vue';

const state = vi.hoisted(() => ({ allowed: true }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: false }, hasPermission: () => state.allowed })
}));
vi.mock('@/api/financeSubjects', () => ({
  fetchFinanceSubjects: vi.fn(),
  fetchFinanceSubject: vi.fn(),
  fetchSubjectTree: vi.fn(),
  createFinanceSubject: vi.fn(),
  updateFinanceSubject: vi.fn(),
  deleteFinanceSubject: vi.fn()
}));

const subject: FinanceSubject = {
  id: 'subject',
  parent_id: 'parent',
  level: 3,
  name: '合成科目',
  status: 'ACTIVE',
  full_path: '费用 / 一级 / 合成科目',
  path_names: ['费用', '一级', '合成科目'],
  effective_status: 'ACTIVE',
  blocked_by_ancestor: null,
  child_count: 0,
  affected_path_count: 1,
  can_delete: true,
  delete_block_reason: null,
  etag: '"v1"',
  created_at: '',
  updated_at: ''
};
const result = (data = [subject]): FinanceSubjectPage => ({
  data,
  meta: { page: 1, page_size: 50, total: data.length, total_pages: 1 }
});

let wrapper: VueWrapper;
const open = async (immediate = false) => {
  wrapper = (await mountFinance(FinanceSubjects, { immediate })).wrapper;
};
const submitFilters = async () => {
  await wrapper.get('form.list-filters').trigger('submit');
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  state.allowed = true;
  vi.mocked(fetchFinanceSubjects).mockResolvedValue(result());
  vi.mocked(fetchFinanceSubject).mockResolvedValue(subject);
  vi.mocked(fetchSubjectTree).mockResolvedValue(result([]));
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

describe('三级科目', () => {
  it('默认末级完整路径服务端分页与搜索', async () => {
    await open();
    expect(wrapper.text()).toContain(subject.full_path);
    expect(fetchFinanceSubjects).toHaveBeenCalledWith(
      { page: 1, page_size: 50, q: '', level: 3 },
      expect.any(AbortSignal)
    );
    await wrapper.get('.list-search input').setValue('路径');
    await submitFilters();
    expect(fetchFinanceSubjects).toHaveBeenLastCalledWith(
      { page: 1, page_size: 50, q: '路径', level: 3 },
      expect.any(AbortSignal)
    );
  });

  it('选全部层级时不传层级条件', async () => {
    await open();
    wrapper.findAllComponents({ name: 'ElSelect' })[0].vm.$emit('update:modelValue', 'ALL');
    await submitFilters();
    expect(fetchFinanceSubjects).toHaveBeenLastCalledWith({ page: 1, page_size: 50, q: '' }, expect.any(AbortSignal));
  });

  it('忽略迟到列表并保留刷新失败前的数据', async () => {
    let finish!: (value: FinanceSubjectPage) => void;
    vi.mocked(fetchFinanceSubjects).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    await open(true);
    await submitFilters();
    finish(result([{ ...subject, name: '过期', full_path: '过期' }]));
    await flushPromises();
    expect(wrapper.text()).not.toContain('过期');
    vi.mocked(fetchFinanceSubjects).mockRejectedValueOnce(new Error('网络失败'));
    await click(wrapper, '刷新');
    expect(wrapper.text()).toContain('刷新失败，保留上次结果');
    expect(wrapper.text()).toContain(subject.full_path);
  });

  it('没有查看权限不请求接口', async () => {
    state.allowed = false;
    await open();
    expect(fetchFinanceSubjects).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('没有会计科目查看权限');
  });

  it('新增防重复并在超时后重放同键同体', async () => {
    await open();
    await click(wrapper, '新增科目');
    const level = wrapper.get('.dialog-test').findAllComponents({ name: 'ElSelect' })[0];
    level.vm.$emit('update:modelValue', 1);
    level.vm.$emit('change', 1);
    await flushPromises();
    await wrapper.get('.dialog-test input[aria-label="科目名称"]').setValue('新根科目');
    let reject!: (error: AxiosError) => void;
    vi.mocked(createFinanceSubject).mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        })
    );
    await Promise.all([button(wrapper, '保存科目').trigger('click'), button(wrapper, '保存科目').trigger('click')]);
    await flushPromises();
    expect(createFinanceSubject).toHaveBeenCalledTimes(1);
    reject(new AxiosError('timeout'));
    await flushPromises();
    expect(wrapper.text()).toContain('提交结果尚未确认');
    vi.mocked(createFinanceSubject).mockResolvedValue(subject);
    await click(wrapper, '重试原提交');
    expect(createFinanceSubject).toHaveBeenCalledTimes(2);
    expect(vi.mocked(createFinanceSubject).mock.calls[0]).toEqual(vi.mocked(createFinanceSubject).mock.calls[1]);
  });

  it('编辑只提交名称和状态，改名前先说明影响范围', async () => {
    await open();
    await runRowAction(wrapper, 'edit');
    await wrapper.get('.dialog-test input[aria-label="科目名称"]').setValue('新名称');
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await click(wrapper, '保存科目');
    expect(confirm.mock.calls[0][0]).toContain('变为“费用 / 一级 / 新名称”，影响 1 条完整路径');
    expect(updateFinanceSubject).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await click(wrapper, '保存科目');
    expect(updateFinanceSubject).toHaveBeenCalledWith('subject', { name: '新名称', status: 'ACTIVE' }, '"v1"');
  });

  it('上级分类按层展开，回到上一层重新读取', async () => {
    const root = { ...subject, id: 'root', level: 1, parent_id: null, name: '费用', full_path: '费用', child_count: 2 };
    vi.mocked(fetchSubjectTree).mockResolvedValue(result([root]));
    await open();
    await click(wrapper, '维护上级分类');
    expect(fetchSubjectTree).toHaveBeenLastCalledWith({ page: 1, page_size: 20 }, expect.any(AbortSignal));
    await click(wrapper, '2 项 · 展开');
    expect(fetchSubjectTree).toHaveBeenLastCalledWith(
      { page: 1, page_size: 20, parent_id: 'root' },
      expect.any(AbortSignal)
    );
    await click(wrapper, '全部费用类型');
    expect(fetchSubjectTree).toHaveBeenLastCalledWith({ page: 1, page_size: 20 }, expect.any(AbortSignal));
  });
});
