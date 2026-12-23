import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { RouterView, createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import IssueDetail from '../issue-detail/index.vue';
import { detail, product } from '../issue-form/spec-fixtures';
import IssueList from './index.vue';

const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn(), detail: vi.fn(), directTasks: vi.fn() }));
const access = vi.hoisted(() => ({ superuser: true }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: access.superuser }, hasPermission: () => access.superuser })
}));
vi.mock('@/api/materialIssues', () => ({
  materialIssueProductImageUrl: () => '',
  fetchMaterialIssues: api.list,
  fetchMaterialIssueOptions: api.options,
  fetchMaterialIssue: api.detail,
  fetchDirectIssueTasks: api.directTasks,
  previewMaterialIssue: vi.fn(),
  confirmMaterialIssue: vi.fn(),
  returnMaterialIssue: vi.fn()
}));

const dialogStub = {
  props: { modelValue: Boolean, title: String },
  template: '<section><slot/><slot name="footer"/></section>'
};
const page = (rows: object[]) => ({ data: rows, meta: { total: rows.length, total_pages: 1 } });
const listPath = '/workshop/material-issues';

let wrapper: VueWrapper;
async function open(url = listPath) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { name: 'material-issues', path: listPath, component: IssueList },
      { name: 'material-issue-direct-new', path: `${listPath}/direct`, component: { render: () => null } },
      { name: 'material-issue-detail', path: `${listPath}/:issueId`, component: IssueDetail }
    ]
  });
  await router.push(url);
  wrapper = mount(RouterView, {
    global: { plugins: [router, ElementPlus], stubs: { AppWindowDialog: dialogStub, ProductImage: true } }
  });
  await flushPromises();
  return router;
}

async function click(text: string) {
  await wrapper
    .findAll('button')
    .find(item => item.text() === text)!
    .trigger('click');
  await flushPromises();
}

/** 按表头取每行对应列的文字 */
function columns(labels: string[]) {
  const headers = wrapper.findAll('thead th').map(cell => cell.text());
  return wrapper
    .findAll('tbody tr')
    .map(row => labels.map(label => row.findAll('td')[headers.indexOf(label)]!.text().replace(/\s+/g, ' ')));
}

beforeEach(() => {
  vi.resetAllMocks();
  access.superuser = true;
  api.list.mockResolvedValue(page([{ ...detail(), status: 'ISSUED', status_display: '已出库' }]));
  api.options.mockResolvedValue({
    production_tasks: [],
    workshops: [
      { id: 'w-1', name: '金工车间' },
      { id: 'w-2', name: '车缝车间' }
    ],
    recipients: [{ id: 'r-1', name: '领料人', workshop_id: 'w-1' }]
  });
});
afterEach(() => wrapper.unmount());

describe('领料单列表内容', () => {
  it.each([
    {
      fields: { specification_display: '47*55*79', color: '酒红色', material: 'PE' },
      expected: ['折叠椅47*55*79', '酒红色', 'PE']
    },
    { fields: { specification_display: '', color: '', material: '' }, expected: ['折叠椅—', '—', '—'] }
  ])('规格在产品名称下方，颜色材质分列，空值不回退拼接属性 %#', async ({ fields, expected }) => {
    const specification = '47*55*79；颜色：酒红色；材质：PE';
    api.list.mockResolvedValue(page([{ ...detail(), product: { ...product, specification, ...fields } }]));
    await open();
    expect(columns(['发起来源', '产品', '颜色', '材质'])).toEqual([['车间发起', ...expected]]);
  });

  it('整单领料单列发起来源，按真实款色逐列去重，历史空单保留领料方式', async () => {
    const chair = { product_name: '扶手椅', specification: '52×52', color: '宝蓝', material: '钢管' };
    const base = { ...detail(), product: null };
    api.list.mockResolvedValue(
      page([
        {
          ...base,
          id: 'one',
          is_warehouse_direct: true,
          issue_scope: 'TASK_METAL',
          product_summary: [chair, { ...chair, color: ' 大红 ' }, { ...chair, color: '大红', material: '' }]
        },
        {
          ...base,
          id: 'two',
          is_warehouse_direct: false,
          issue_scope: 'TASK_ASSEMBLY',
          product_summary: [
            chair,
            { product_name: '行军床', specification: '190×63', color: '宝蓝', material: '涤纶布' }
          ]
        },
        { ...base, id: 'three', issue_scope: 'TASK_SEWING', product_summary: [] },
        { ...base, id: 'four', assembly_products: [{ label: '旧款标签' }], product_summary: [chair] }
      ])
    );
    await open();
    expect(columns(['发起来源', '产品', '颜色', '材质'])).toEqual([
      ['仓库发起', '扶手椅 · 整单管材52×52', '宝蓝、大红', '钢管'],
      ['车间发起', '扶手椅、行军床 · 装配整单领料52×52、190×63', '宝蓝', '钢管、涤纶布'],
      ['车间发起', '车缝整单领料—', '—', '—'],
      ['车间发起', '扶手椅52×52', '宝蓝', '钢管']
    ]);
  });
});

describe('筛选和跳转', () => {
  it('查看领料单和返回列表都切换当前画面并保留查询条件', async () => {
    api.detail.mockResolvedValue({ data: { ...detail(), status: 'ISSUED' }, etag: '"issue-1"' });
    const router = await open(`${listPath}?status=ISSUED`);
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'ISSUED', ordering: '-created_at' }));
    await wrapper.get('tbody tr button').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe(`${listPath}/issue-1?status=ISSUED`);
    expect(wrapper.get('h1').text()).toBe('领料单 领料-001');

    await click('返回列表');
    expect(router.currentRoute.value.fullPath).toBe(`${listPath}?status=ISSUED`);
    expect(wrapper.get('h1').text()).toBe('车间领料');
  });

  it('换车间后清掉不属于该车间的领料人，点查询按钮才请求', async () => {
    await open(`${listPath}?workshop_id=w-1&recipient_id=r-1`);
    const select = wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === '车间')!;
    select.vm.$emit('update:modelValue', 'w-2');
    select.vm.$emit('change', 'w-2');
    await flushPromises();
    expect(api.list).toHaveBeenCalledTimes(1);
    await wrapper.get('form.list-filters').trigger('submit');
    await flushPromises();
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ workshop_id: 'w-2', recipient_id: '' }));
  });

  it('从排产带任务进来只看该任务并隐藏筛选，再点菜单回到全部', async () => {
    const router = await open(`${listPath}?production_task_id=task-1&product_line_id=product-1`);
    expect(api.list).toHaveBeenLastCalledWith(
      expect.objectContaining({ production_task_id: 'task-1', product_line_id: 'product-1' })
    );
    expect(wrapper.find('form.list-filters').exists()).toBe(false);
    await router.push(listPath);
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe(listPath);
    expect(wrapper.find('form.list-filters').exists()).toBe(true);
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ production_task_id: '', product_line_id: '' }));
  });
});

describe('仓库直接领料入口', () => {
  it('没有直接领料权限时只提示从作业计划发起', async () => {
    access.superuser = false;
    await open();
    expect(wrapper.text()).toContain('生产领料从作业计划发起。');
    expect(wrapper.findAll('button').some(item => item.text() === '直接领料')).toBe(false);
  });

  it('选任务后只显示可办作业，提示待审单，单款金工直接带入原计划和产品', async () => {
    const source = {
      plan_category: 'METAL',
      issue_scope: 'PRODUCT',
      workshop_id: 'workshop-1',
      product_line_id: 'product-1',
      schedule_product_id: 'plan-1'
    };
    api.directTasks.mockResolvedValue([{ id: 'task-1', task_number: '生产001', choices: [source] }]);
    const router = await open();
    expect(wrapper.text()).not.toContain('整单包材领料');
    await click('直接领料');
    const picker = wrapper.getComponent(dialogStub);
    picker.getComponent(ElSelect).vm.$emit('change', 'task-1');
    await flushPromises();
    expect(picker.text()).toContain('领料-001');
    expect(picker.text()).toContain('查看原单');
    expect(picker.text()).not.toContain('裁剪');
    await click('金工');
    expect(router.currentRoute.value.name).toBe('material-issue-direct-new');
    expect(router.currentRoute.value.query).toEqual({ production_task_id: 'task-1', ...source });
  });
});
