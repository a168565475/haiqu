import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/productionTasks';
import RowActions from '@/components/list/row-actions.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import TaskList from './index.vue';

const auth = vi.hoisted(() => ({
  user: { production_task_pmc_approval_enabled: true },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name),
  moduleCan: (name: string, legacy: string): boolean => auth.permissions.has(name) || auth.permissions.has(legacy)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/productionTasks', async original => {
  const actual = await original<typeof import('@/api/productionTasks')>();
  return {
    ...Object.fromEntries(
      Object.entries(actual).map(([key, value]) => [key, typeof value === 'function' ? vi.fn() : value])
    )
  };
});
vi.mock('@/components/productionScheduling/ProductionTaskScheduleDialog.vue', () => ({
  default: { render: () => null }
}));
vi.mock('../ProductionTaskCostPanel.vue', () => ({ default: { render: () => null } }));

const all = {
  change: 'production_tasks.change_productiontask',
  confirm: 'production_tasks.confirm_productiontask',
  delete: 'production_tasks.delete_productiontask',
  finish: 'access_control.finish_productiontask',
  cancel: 'access_control.cancel_productiontask'
};
const task = {
  id: 't1',
  task_number: 'T0001',
  status: 'IN_PRODUCTION',
  status_display: '生产中',
  sales_order_id: null as string | null,
  source_sales_order_number: '',
  total_quantity: '100',
  products: [],
  salesperson: { display_name: '业务员' },
  followers: [],
  delivery_date: '2026-12-31',
  allowed_permissions: Object.values(all)
};

let wrapper: VueWrapper;
async function open(row: Partial<typeof task> = {}, url = '/list') {
  vi.mocked(api.fetchProductionTasks).mockResolvedValue({
    data: [{ ...task, ...row }],
    meta: { total: 1, total_pages: 1 }
  } as never);
  const page = await mountListPage(TaskList, url, [
    'production-task-detail',
    'production-task-edit',
    'production-task-create'
  ]);
  wrapper = page.wrapper;
  return page;
}
const actionKeys = () => rowActionKeys(wrapper);
async function choose(key: string) {
  wrapper.findComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
}
const dialogButton = (text: string) =>
  [...document.querySelectorAll<HTMLButtonElement>('.el-dialog button')].find(item =>
    item.textContent?.includes(text)
  )!;

beforeEach(() => {
  vi.clearAllMocks();
  auth.permissions.clear();
  auth.user.production_task_pmc_approval_enabled = true;
  vi.mocked(api.fetchProductionTaskFilterOptions).mockResolvedValue({ salespeople: [] } as never);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('生产任务单列表', () => {
  it('显示字段与旧页一致', async () => {
    await open();
    expect(wrapper.findAll('thead th').map(cell => cell.text())).toEqual([
      '任务编号',
      '销售订单',
      '产品',
      '规格',
      '材质',
      '颜色',
      '数量',
      '人民币金额合计',
      '交期',
      '业务员',
      '跟单员',
      '状态',
      'BOM状态',
      '采购状态',
      '操作'
    ]);
    const row = wrapper.find('tbody tr').text();
    for (const text of ['手动创建', '未添加产品', '待选择', '未建立', '未发起']) expect(row).toContain(text);
  });

  it.each([
    ['生产中', { status: 'IN_PRODUCTION' }, ['view', 'edit', 'finish', 'cancel', 'delete']],
    ['待 PMC 确认', { status: 'PENDING_VALIDATION' }, ['view', 'edit', 'confirm', 'cancel', 'delete']],
    ['已完成', { status: 'COMPLETED' }, ['view', 'delete']],
    ['已取消', { status: 'CANCELLED' }, ['view', 'delete']],
    ['单据没有授权', { allowed_permissions: [] }, ['view']],
    ['只有编辑授权', { allowed_permissions: [all.change] }, ['view', 'edit']]
  ])('操作按状态和单据权限显示：%s', async (_name, row, expected) => {
    await open(row);
    expect(actionKeys()).toEqual(expected);
  });

  it('不启用 PMC 审批时没有 PMC 确认；成本按账号权限显示', async () => {
    auth.user.production_task_pmc_approval_enabled = false;
    auth.permissions.add('production_tasks.view_productiontaskcost');
    await open({ status: 'PENDING_VALIDATION' });
    expect(actionKeys()).toEqual(['view', 'cost', 'edit', 'cancel', 'delete']);
  });

  it('取消订单必须填原因，并用提交前重新取得的版本号', async () => {
    vi.mocked(api.fetchProductionTask).mockResolvedValue({ data: task, etag: 'v2' } as never);
    const warning = vi.spyOn(ElMessage, 'warning');
    await open();
    await choose('cancel');
    dialogButton('确认取消').click();
    await flushPromises();
    expect(warning).toHaveBeenCalledWith('请填写取消原因。');
    const input = document.querySelector<HTMLTextAreaElement>('.el-dialog textarea')!;
    input.value = '客户撤单';
    input.dispatchEvent(new Event('input'));
    dialogButton('确认取消').click();
    await flushPromises();
    expect(api.cancelProductionTask).toHaveBeenCalledWith('t1', '客户撤单', 'v2');
    expect(api.fetchProductionTasks).toHaveBeenCalledTimes(2);
  });

  it('从其他页面带 finish 进入：登记数量完结；权限收回后不能提交', async () => {
    const linked = { ...task, sales_order_id: 's1' };
    vi.mocked(api.fetchProductionTask).mockResolvedValue({ data: linked, etag: 'v2' } as never);
    const { router } = await open(linked, '/list?finish=t1&status=IN_PRODUCTION');
    expect(router.currentRoute.value.query).toEqual({ status: 'IN_PRODUCTION' });
    vi.mocked(api.fetchProductionTask).mockResolvedValueOnce({
      data: { ...linked, allowed_permissions: [] },
      etag: 'v3'
    } as never);
    dialogButton('确认结束').click();
    await flushPromises();
    expect(api.finishProductionTask).not.toHaveBeenCalled();
    dialogButton('确认结束').click();
    await flushPromises();
    expect(api.finishProductionTask).toHaveBeenCalledWith('t1', '', 'v2', {
      actual_quantity: '100',
      actual_good_quantity: '100'
    });
  });

  it('删除：没有版本号不提交；版本过期提示刷新', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    const errorMessage = vi.spyOn(ElMessage, 'error');
    await open();
    vi.mocked(api.fetchProductionTask).mockResolvedValueOnce({ data: task, etag: '' } as never);
    await choose('delete');
    expect(api.deleteProductionTask).not.toHaveBeenCalled();
    vi.mocked(api.fetchProductionTask).mockResolvedValue({ data: task, etag: 'v5' } as never);
    vi.mocked(api.deleteProductionTask).mockRejectedValueOnce(
      Object.assign(new Error('412'), {
        isAxiosError: true,
        response: { status: 412, data: { detail: '单据已更新。' } }
      })
    );
    await choose('delete');
    expect(api.deleteProductionTask).toHaveBeenCalledWith('t1', 'v5');
    expect(errorMessage).toHaveBeenLastCalledWith(expect.stringContaining('请刷新列表后重试。'));
  });

  it('没有新建权限不显示新建按钮', async () => {
    await open();
    expect(() => button(wrapper, '新建生产任务单')).toThrow();
  });
});
