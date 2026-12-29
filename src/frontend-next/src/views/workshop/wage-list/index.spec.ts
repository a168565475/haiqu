import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElDatePicker, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchReportingContext, fetchWageSchemes } from '@/api/workshopReporting';
import { button, mountListPage } from '@/test/list-page';
import WageList from './index.vue';

const auth = vi.hoisted(() => ({ user: { is_superuser: true }, permissions: new Set<string>() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: auth.user, hasPermission: (name: string) => auth.permissions.has(name) })
}));
vi.mock('@/api/workshopReporting', () => ({ fetchReportingContext: vi.fn(), fetchWageSchemes: vi.fn() }));
vi.mock('../wage-schemes/WageSchemeDetailDialog.vue', () => ({
  default: { name: 'WageSchemeDetailDialog', props: ['modelValue', 'schemeId'], render: () => null }
}));

const scheme = {
  id: 'scheme-1',
  scheme_number: 'GJ-1',
  declared_total: '0.6000',
  estimated_total: '120.0600' as string | null,
  status: 'APPROVED',
  status_display: '已批准',
  parent_scheme: null as object | null,
  can_create_change: true,
  can_withdraw: false,
  production_task: { task_number: 'SC-1' },
  product: { number: 'P-1', name: '示例椅', specification: '60×40cm' },
  workshop: { name: '金工车间' },
  crafts: [{ name: '管材加工' }, { name: '焊接' }],
  updated_at: '2026-09-28T07:20:00+08:00'
};

function respond(rows: object[]) {
  vi.mocked(fetchWageSchemes).mockResolvedValue({ data: rows, meta: { total: rows.length, total_pages: 1 } } as never);
}

let wrapper: VueWrapper;
const open = async (url = '/list') => {
  const page = await mountListPage(WageList, url, ['wage-scheme-new', 'wage-scheme-detail', 'wage-scheme-change']);
  wrapper = page.wrapper;
  return page;
};
const lastQuery = () => vi.mocked(fetchWageSchemes).mock.lastCall![0];
const rowButtons = (index = 0) =>
  wrapper
    .findAll('.el-table__body tbody tr')
    [index].findAll('button')
    .map(item => item.text());

async function choose(testId: string, value: string) {
  const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('data-testid') === testId)!;
  select.vm.$emit('update:modelValue', value);
  await flushPromises();
  select.vm.$emit('change', value);
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  auth.user.is_superuser = true;
  auth.permissions.clear();
  vi.mocked(fetchReportingContext).mockResolvedValue({
    workshops: [{ id: 'workshop-1', name: '金工车间' }]
  } as never);
  respond([scheme]);
});
afterEach(() => wrapper.unmount());

describe('工价方案列表', () => {
  it('显示字段与旧页一致，不展示版本', async () => {
    respond([scheme, { ...scheme, id: 'scheme-2', parent_scheme: { id: 'x' }, status: 'PENDING_APPROVAL' }]);
    await open();
    expect(wrapper.findAll('thead th').map(cell => cell.text())).toEqual([
      '生产任务单号',
      '方案编号',
      '产品名称',
      '所属车间',
      '所属工艺',
      '类型',
      '工价合计',
      '金额合计',
      '审批状态',
      '更新时间',
      '操作'
    ]);
    const [first, second] = wrapper.findAll('.el-table__body tbody tr').map(row => row.text());
    for (const text of [
      'SC-1',
      'GJ-1',
      '示例椅',
      'P-1 · 60×40cm',
      '管材加工、焊接',
      '新增',
      '已批准',
      '2026-09-28 07:20'
    ]) {
      expect(first).toContain(text);
    }
    expect(second).toContain('变更');
    expect(second).toContain('待厂长审批');
  });

  it('金额最多显示三位小数并去掉末尾零', async () => {
    await open();
    expect(wrapper.findAll('td.wage-money').map(cell => cell.text())).toEqual(['¥0.6', '¥120.06']);
  });

  it('金额依据缺失显示横线，真实零金额显示零', async () => {
    respond([
      { ...scheme, declared_total: '0', estimated_total: null },
      { ...scheme, id: 'scheme-zero', declared_total: '0', estimated_total: '0.0000' }
    ]);
    await open();
    expect(wrapper.findAll('td.wage-money').map(cell => cell.text())).toEqual(['¥0', '—', '¥0', '¥0']);
  });

  it('筛选和排序会把真实参数传给列表接口，重置后全部清空', async () => {
    await open();
    expect(lastQuery()).toMatchObject({ page: 1, ordering: '-updated_at', updated_from: undefined });

    await choose('wage-workshop-filter', 'workshop-1');
    expect(lastQuery()).toMatchObject({ workshop_id: 'workshop-1', updated_from: undefined, updated_to: undefined });
    await choose('wage-status-filter', 'RETURNED');
    await choose('wage-type-filter', 'CHANGE');
    expect(lastQuery()).toMatchObject({ workshop_id: 'workshop-1', status: 'RETURNED', scheme_type: 'CHANGE' });

    const picker = wrapper.findComponent(ElDatePicker);
    picker.vm.$emit('update:modelValue', ['2026-09-01', '2026-09-30']);
    picker.vm.$emit('change', ['2026-09-01', '2026-09-30']);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ updated_from: '2026-09-01', updated_to: '2026-09-30' });
    picker.vm.$emit('update:modelValue', null);
    picker.vm.$emit('change', null);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ updated_from: undefined, updated_to: undefined });

    await choose('wage-ordering', 'updated_at');
    expect(lastQuery()).toMatchObject({ ordering: 'updated_at' });
    await wrapper.find('.list-search input').setValue(' 示例椅 ');
    await wrapper.find('form').trigger('submit');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ search: '示例椅', ordering: 'updated_at', scheme_type: 'CHANGE' });

    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({
      search: undefined,
      workshop_id: undefined,
      status: undefined,
      scheme_type: undefined,
      ordering: '-updated_at'
    });
  });

  it('查看只改地址栏的 detail，窗口按它打开；关闭后保留其他条件', async () => {
    const { router } = await open('/list?status=APPROVED');
    const dialog = wrapper.getComponent({ name: 'WageSchemeDetailDialog' });
    expect(dialog.props()).toMatchObject({ modelValue: false, schemeId: null });
    await button(wrapper, '查看').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ status: 'APPROVED', detail: 'scheme-1' });
    expect(dialog.props()).toMatchObject({ modelValue: true, schemeId: 'scheme-1' });
    dialog.vm.$emit('update:modelValue', false);
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ status: 'APPROVED' });
    expect(fetchWageSchemes).toHaveBeenCalledTimes(1);
  });

  it('处理和变更按权限与单据状态出现', async () => {
    respond([
      scheme,
      { ...scheme, id: 'pending', status: 'PENDING_APPROVAL', can_create_change: false, can_decide: true },
      { ...scheme, id: 'mine', status: 'PENDING_APPROVAL', can_create_change: false, can_withdraw: true },
      { ...scheme, id: 'draft', status: 'DRAFT', can_create_change: false },
      { ...scheme, id: 'final', status: 'PENDING_FINAL', status_display: '待总经理审批', can_create_change: false }
    ]);
    const buttons = () => [0, 1, 2, 3, 4].map(index => rowButtons(index));
    await open();
    expect(buttons()).toEqual([['查看', '变更'], ['查看', '处理'], ['查看', '处理'], ['查看', '处理'], ['查看']]);
    expect(wrapper.text()).toContain('待总经理审批');
    expect(wrapper.text()).toContain('新增工价方案');
    wrapper.unmount();

    auth.user.is_superuser = false;
    await open();
    expect(buttons()).toEqual([['查看'], ['查看', '处理'], ['查看', '处理'], ['查看'], ['查看']]);
    expect(wrapper.text()).not.toContain('新增工价方案');
    wrapper.unmount();

    // 只有新增权限、没有提交权限时不能新增；有变更权限但不能提交时也不能变更
    auth.permissions.add('workshop_reporting.add_wagescheme').add('workshop_reporting.change_wagescheme');
    await open();
    expect(wrapper.text()).not.toContain('新增工价方案');
    expect(rowButtons()).toEqual(['查看']);
    wrapper.unmount();

    auth.permissions.add('workshop_reporting.submit_wagescheme');
    await open();
    expect(wrapper.text()).toContain('新增工价方案');
    expect(buttons()).toEqual([['查看', '变更'], ['查看', '处理'], ['查看', '处理'], ['查看', '处理'], ['查看']]);
  });

  it('车间选项读取失败时列表仍可用，并可重试', async () => {
    vi.mocked(fetchReportingContext).mockRejectedValueOnce(new Error('offline'));
    await open();
    expect(wrapper.text()).toContain('车间筛选选项加载失败，列表仍可正常查看。');
    expect(wrapper.text()).toContain('GJ-1');
    await button(wrapper, '重试').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('车间筛选选项加载失败');
  });
});
