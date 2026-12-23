import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { deleteCustomer, exportCustomers, fetchCustomer, fetchCustomers } from '@/api/customers';
import RowActions from '@/components/list/row-actions.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import CustomerList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
const downloadBlob = vi.hoisted(() => vi.fn());
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    hasPermission: (name: string) => permissions.has(name),
    canFor: (name: string, row: { allowed: string[] }) => row.allowed.includes(name)
  })
}));
vi.mock('@/api/customers', () => ({
  fetchCustomers: vi.fn(),
  fetchCustomer: vi.fn(),
  deleteCustomer: vi.fn(),
  exportCustomers: vi.fn(),
  fetchCustomerOptions: vi.fn(async () => ({ activity_statuses: [], customer_grades: [], country_options: [] }))
}));
vi.mock('@/composables/useOptions', async () => {
  const { ref } = await import('vue');
  return { useOptions: () => ({ options: ref([]), configVersion: ref(null), load: vi.fn(async () => {}) }) };
});
vi.mock('@/utils/download', () => ({ downloadBlob, exportFilename: (title: string) => `${title}.csv` }));
vi.mock('../CustomerCreateDialog.vue', () => ({ default: { render: () => null } }));
vi.mock('../CustomerEditDialog.vue', () => ({ default: { render: () => null } }));

const change = 'customers.change_customeraccount';
const remove = 'customers.delete_customeraccount';
const customer = {
  id: 'c1',
  account_name: '测试客户',
  primary_country_code: 'DE',
  customer_grade: { item_code: 'A' },
  activity: null,
  primary_owner: null,
  last_12m_sales_amount: '128400.50',
  last_12m_sales_order_count: 3,
  recent_order: null,
  last_contact_at: null,
  next_follow_up_at: null,
  allowed: [change, remove]
};

let wrapper: VueWrapper;
const open = async (url = '/list') => {
  const page = await mountListPage(CustomerList, url, ['customer-detail']);
  wrapper = page.wrapper;
  return page;
};
const actionKeys = () => rowActionKeys(wrapper);

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  vi.mocked(fetchCustomers).mockResolvedValue({ data: [customer], meta: { total: 1, total_pages: 1 } } as never);
});
afterEach(() => wrapper.unmount());

describe('客户列表', () => {
  it('显示字段与旧页一致', async () => {
    await open();
    const headers = wrapper.findAll('thead th').map(cell => cell.text());
    expect(headers).toEqual([
      '客户名称',
      '国家/地区',
      '等级',
      '客户状态',
      '负责人',
      '近12个月销售额',
      '最近订单',
      '最近联系',
      '下次跟进',
      '跟进状态',
      '风险',
      '操作'
    ]);
    const row = wrapper.find('tbody tr').text();
    for (const text of ['测试客户', '德国', '数据不足', 'CNY 128,400.5', '未安排']) expect(row).toContain(text);
  });

  it('编辑和删除同时要求账号权限和单据权限', async () => {
    await open();
    expect(actionKeys()).toEqual(['detail']);
    wrapper.unmount();
    permissions.add(change).add(remove);
    await open();
    expect(actionKeys()).toEqual(['detail', 'edit', 'delete']);
    wrapper.unmount();
    vi.mocked(fetchCustomers).mockResolvedValue({
      data: [{ ...customer, allowed: [change] }],
      meta: { total: 1, total_pages: 1 }
    } as never);
    await open();
    expect(actionKeys()).toEqual(['detail', 'edit']);
  });

  it('删除先取最新版本，确认后带版本号提交', async () => {
    permissions.add(remove);
    vi.mocked(fetchCustomer).mockResolvedValue({ data: customer, etag: '"v7"' } as never);
    vi.mocked(deleteCustomer).mockResolvedValue({ deleted_count: 4 } as never);
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open();
    wrapper.findComponent(RowActions).vm.$emit('select', 'delete');
    await flushPromises();
    expect(deleteCustomer).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    wrapper.findComponent(RowActions).vm.$emit('select', 'delete');
    await flushPromises();
    expect(deleteCustomer).toHaveBeenCalledWith('c1', '"v7"');
    expect(fetchCustomers).toHaveBeenCalledTimes(2);
  });

  it('导出使用当前已应用的筛选', async () => {
    vi.mocked(exportCustomers).mockResolvedValue(new Blob());
    await open('/list?country_code=DE&activity_status=ACTIVE');
    await wrapper.find('.list-search input').setValue('未应用');
    await button(wrapper, '导出').trigger('click');
    await flushPromises();
    expect(vi.mocked(exportCustomers).mock.calls[0][0]).toMatchObject({
      country_code: 'DE',
      activity_status: 'ACTIVE',
      q: undefined
    });
    expect(downloadBlob).toHaveBeenCalledWith(expect.any(Blob), '客户列表.csv');
  });

  it('没有数据时区分筛选无结果和尚未建档', async () => {
    vi.mocked(fetchCustomers).mockResolvedValue({ data: [], meta: { total: 0, total_pages: 0 } } as never);
    await open();
    expect(wrapper.text()).toContain('暂无客户数据');
    wrapper.unmount();
    await open('/list?q=x');
    expect(wrapper.text()).toContain('没有符合当前条件的客户');
  });
});
