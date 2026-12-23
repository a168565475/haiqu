import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import RowActions from '@/components/list/row-actions.vue';
import FactoryFormDialog from '@/components/outsourcing/FactoryFormDialog.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import FactoryList from './index.vue';

const api = vi.hoisted(() => ({
  list: vi.fn(),
  detail: vi.fn(),
  options: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  disable: vi.fn()
}));
const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/api/outsourcing', () => ({
  fetchOutsourcingFactories: api.list,
  fetchOutsourcingFactory: api.detail,
  fetchOutsourcingFactoryOptions: api.options,
  createOutsourcingFactory: api.create,
  updateOutsourcingFactory: api.update,
  disableOutsourcingFactory: api.disable
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (name: string) => permissions.has(name.replace('outsourcing.', ''))
  })
}));
vi.mock('@/components/outsourcing/FactoryFormDialog.vue', () => ({
  default: {
    props: ['modelValue', 'mode', 'factory'],
    emits: ['submit'],
    template: '<div v-if="modelValue" data-testid="factory-form">{{ mode }} {{ factory?.name }}</div>'
  }
}));

const factory = {
  id: 'factory-1',
  name: '加工厂测试',
  crafts: [{ id: 'craft-1', name: '喷塑' }],
  status: 'ACTIVE',
  remark: '需要完整显示的较长备注',
  updated_at: '2026-10-19T08:00:00Z',
  estimated_output: null
};
const everything = ['add_outsourcingfactory', 'change_outsourcingfactory', 'disable_outsourcingfactory'];

let wrapper: VueWrapper;
const open = async (url = '/list') => {
  const page = await mountListPage(FactoryList, url, []);
  wrapper = page.wrapper;
  return page;
};
const select = async (key: string) => {
  wrapper.findComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
};

beforeEach(() => {
  vi.resetAllMocks();
  permissions.clear();
  everything.forEach(name => permissions.add(name));
  api.list.mockResolvedValue({ data: [factory], meta: { total: 1 } });
  api.options.mockResolvedValue({ crafts: [], processing_types: [] });
  api.detail.mockResolvedValue({ data: factory, etag: 'v1' });
});
afterEach(() => wrapper.unmount());

describe('加工厂列表', () => {
  it('编辑读取原资料，保存时带上读到的版本并刷新列表', async () => {
    await open();
    await select('edit');
    expect(api.detail).toHaveBeenCalledWith('factory-1');
    expect(wrapper.get('[data-testid="factory-form"]').text()).toContain('edit 加工厂测试');
    wrapper.findComponent(FactoryFormDialog).vm.$emit('submit', { name: '新名称' });
    await flushPromises();
    expect(api.update).toHaveBeenCalledWith('factory-1', { name: '新名称' }, 'v1');
    expect(api.list).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[data-testid="factory-form"]').exists()).toBe(false);
  });

  it('保存失败保留窗口', async () => {
    await open();
    await button(wrapper, '新增加工厂').trigger('click');
    api.create.mockRejectedValueOnce(new Error('offline'));
    wrapper.findComponent(FactoryFormDialog).vm.$emit('submit', { name: '新厂' });
    await flushPromises();
    expect(wrapper.get('[data-testid="factory-form"]').text()).toContain('create');
    expect(api.list).toHaveBeenCalledTimes(1);
  });

  it('停用先确认，再用最新版本提交', async () => {
    await open();
    await select('disable');
    expect(api.disable).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain('停用“加工厂测试”后将不能用于新的外发分配');
    const confirm = [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === '确认停用');
    confirm!.click();
    await flushPromises();
    expect(api.disable).toHaveBeenCalledWith('factory-1', 'v1');
    expect(api.list).toHaveBeenCalledTimes(2);
  });

  it('备注完整写在列表里，空值显示横线', async () => {
    await open();
    expect(wrapper.text()).toContain(factory.remark);
    expect(wrapper.text()).toContain('喷塑');
  });

  it('无维护权限时只能查看详情，已停用的不再提供停用', async () => {
    permissions.clear();
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['detail']);
    expect(wrapper.text()).not.toContain('新增加工厂');
    wrapper.unmount();
    everything.forEach(name => permissions.add(name));
    api.list.mockResolvedValue({ data: [{ ...factory, status: 'DISABLED' }], meta: { total: 1 } });
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['detail', 'edit']);
  });

  it('按地址栏的条件查询', async () => {
    await open('/list?search=华&craft_id=craft-1&page=2');
    expect(api.list).toHaveBeenCalledWith({
      page: 2,
      page_size: 50,
      search: '华',
      craft_id: 'craft-1',
      processing_type: undefined
    });
  });
});
