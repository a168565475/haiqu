import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import RowActions from '@/components/list/row-actions.vue';
import { requestGuide } from '@/components/guide/guide-request';
import { page as body } from '@/test/guide';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import OrderList from './index.vue';

const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn() }));
const late = vi.hoisted(() => ({ sewing: vi.fn(), printing: vi.fn() }));
vi.mock('@/api/sewingOutsourcingWorkbench', () => ({ getSewingOverview: late.sewing }));
vi.mock('@/api/cutPiecePrinting', () => ({ fetchUnorderedPrinting: late.printing }));
vi.mock('@/api/tubeOutsourcing', () => {
  const task = (number: string) => ({
    id: number,
    task_number: number,
    products: [{ product_name: '躺椅', schedule_product_id: `s-${number}` }]
  });
  return { fetchTubeOptions: async () => ({ tasks: [task('HT7'), task('HT8')] }) };
});
const permissions = vi.hoisted(() => ({ superuser: true, values: [] as string[] }));
vi.mock('@/api/unifiedOutsourcing', async original => ({
  ...(await original<object>()),
  fetchUnifiedOutsourcingOrders: api.list,
  fetchUnifiedOutsourcingOptions: api.options
}));
vi.mock('@/components/outsourcing/OutsourcingPrintDialog.vue', () => ({
  default: {
    name: 'PrintDialog',
    props: ['record', 'kind', 'previewOnly'],
    emits: ['close'],
    template: '<div data-testid="print-dialog" />'
  }
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: permissions.superuser },
    hasPermission: (name: string) => permissions.values.includes(name)
  })
}));

const row = {
  id: 'order-1',
  order_number: 'WW-001',
  row_key: 'TUBE:order-1',
  record_type: 'TUBE',
  source_kind: 'PUBLIC_CUTTING',
  source_label: '公共裁剪',
  detail_access: 'TUBE',
  dispatched_quantities: [{ quantity: '183.75', unit: '米' }],
  returned_quantities: [{ quantity: '120', unit: '套' }],
  schedule_number: 'PLAN-001',
  production_task_number: 'HT-001',
  product: { product_name: '折叠椅', product_number: 'PRODUCT-001', material: 'PE' },
  product_count: 1,
  craft: { name: '喷塑' },
  factory_names: ['加工厂'],
  factory_count: 1,
  delivery_date: '2026-10-01',
  planned_amount: '12.5000',
  status: 'PROCESSING',
  status_display: '加工中'
};
type Row = Record<string, unknown>;

let wrapper: VueWrapper;
const respond = (rows: Row[], total = rows.length) => api.list.mockResolvedValue({ data: rows, meta: { total } });

async function open(initial: Row = row, url = '/list') {
  respond([initial]);
  const page = await mountListPage(OrderList, url, [
    'cut-piece-printing-new',
    'workshop-outsourcing-tube-new',
    'production-task-detail'
  ]);
  wrapper = page.wrapper;
  const push = vi.spyOn(page.router, 'push').mockResolvedValue(undefined);
  return { ...page, push };
}

/** 换一批数据后点刷新 */
async function reload(rows: Row[]) {
  respond(rows);
  await button(wrapper, '刷新').trigger('click');
  await flushPromises();
}
const select = async (key: string) => {
  wrapper.findComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
};
const headers = () => wrapper.findAll('.el-table__header th').map(cell => cell.text());
const cell = (label: string, index = 0) =>
  wrapper.findAll('.el-table__body tbody tr')[index]!.findAll('td')[headers().indexOf(label)]!;
const printDialog = () => wrapper.findComponent({ name: 'PrintDialog' });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
  permissions.superuser = true;
  permissions.values = [];
  api.options.mockResolvedValue({ statuses: [], crafts: [], factories: [], source_groups: [] });
});
afterEach(() => wrapper.unmount());

describe('该开还没开的外协单', () => {
  const task = (number: string, day: string) => ({
    task_id: `t-${number}`,
    task_number: number,
    products: '沙滩椅',
    product_count: 2,
    schedule_product_id: `s-${number}`,
    sewing_return_date: day,
    delivery_date: null
  });
  const found = { as_of: '2026-12-29', tasks: [task('HT1', '2026-12-20'), task('HT2', '2027-01-05')] };
  const rows = () => body.findAll('[data-testid="guide-task"]').map(item => item.get('strong').text());
  beforeEach(() => {
    late.sewing.mockResolvedValue({ as_of: found.as_of, unordered: { late: 1, tasks: found.tasks } });
    late.printing.mockResolvedValue(found);
  });

  it('车缝、丝印各提醒一行，点开列的张数和数字一样，去开单接着带', async () => {
    useMenuTodoStore().outsourcing = { SEWING: 1, SCREEN_PRINTING: 1 };
    await open();
    const notices = wrapper.findAll('.todo-notice');
    expect(notices.map(item => item.get('span').text())).toEqual([
      '1 张任务该开车缝外协单，还没开',
      '1 张任务该开丝印外协单，还没开'
    ]);
    await notices[1]!.get('button').trigger('click');
    await vi.waitFor(() => expect(body.text()).toContain('该开还没开的丝印外协单'));
    await flushPromises();
    expect(body.text()).toContain('共 1 张任务');
    expect(late.sewing).not.toHaveBeenCalled();
    const link = wrapper.findAllComponents({ name: 'ActionLink' }).at(-1)!;
    expect(link.props('to')).toEqual({
      name: 'cut-piece-printing-new',
      query: { schedule_product_id: 's-HT1' },
      state: { guide: true }
    });
  });

  it('教我开车缝外发单：先列晚了的，打单号能找到没晚的，选了就带着开', async () => {
    const { push } = await open();
    requestGuide({ path: '/list', key: 'sewing-order', keyword: '' });
    await vi.waitFor(() => expect(rows()).toEqual(['HT1']));
    requestGuide({ path: '/list', key: 'sewing-order', keyword: 'ht2' });
    await vi.waitFor(() => expect(rows()).toEqual(['HT2']));
    await body.get('[data-testid="guide-task"]').trigger('click');
    expect(push).toHaveBeenCalledWith({
      name: 'workshop-outsourcing-tube-new',
      query: { category: 'cutting', schedule_product_id: 's-HT2' },
      state: { guide: true }
    });
  });

  it('教我开喷塑外发单：列还没建过单的，选了就带着开', async () => {
    const { push } = await open();
    requestGuide({ path: '/list', key: 'powder-order', keyword: 'ht7' });
    await vi.waitFor(() => expect(rows()).toEqual(['HT7']));
    await body.get('[data-testid="guide-task"]').trigger('click');
    expect(push).toHaveBeenCalledWith({
      name: 'workshop-outsourcing-tube-new',
      query: { schedule_product_id: 's-HT7' },
      state: { guide: true }
    });
  });

  it('只给开得了的引导', async () => {
    permissions.superuser = false;
    permissions.values = ['outsourcing.view_outsourcingorder', 'outsourcing.add_outsourcingorder'];
    await open();
    requestGuide({ path: '/list', key: 'powder-order', keyword: '' });
    await vi.waitFor(() => expect(rows()).toEqual(['HT8', 'HT7']));
    wrapper.unmount();
    permissions.values = ['outsourcing.manage_cutpieceprinting'];
    await open();
    expect(button(wrapper, '教我开丝印外发单').exists()).toBe(true);
  });
});

describe('外发单操作', () => {
  it('不提供删除、撤销和仓库办理', async () => {
    const { push } = await open({ ...row, warehouse_actions: ['dispatch', 'return'] });
    expect(rowActionKeys(wrapper)).toEqual(['detail', 'print-processing', 'pdf-processing']);
    await select('detail');
    expect(push).toHaveBeenCalledExactlyOnceWith('/workshop/outsourcing/tube/order-1');
  });

  it('管材单可分别打印和下载两种模板', async () => {
    const { push } = await open({ ...row, source_kind: 'TUBE_METAL' });
    expect(rowActionKeys(wrapper)).toEqual([
      'detail',
      'print-processing',
      'print-spray',
      'pdf-processing',
      'pdf-spray'
    ]);
    for (const [key, kind, previewOnly] of [
      ['print-processing', 'processing', false],
      ['print-spray', 'spray', false],
      ['pdf-spray', 'spray', true]
    ] as const) {
      // eslint-disable-next-line no-await-in-loop
      await select(key);
      expect(printDialog().props()).toMatchObject({ kind, previewOnly, record: { id: 'order-1' } });
      printDialog().vm.$emit('close');
      // eslint-disable-next-line no-await-in-loop
      await flushPromises();
      expect(printDialog().exists()).toBe(false);
    }
    expect(push).not.toHaveBeenCalled();
  });

  it('裁片单不能打开喷塑模板', async () => {
    await open({ ...row, source_kind: 'SEWING', craft: { name: '丝印' } });
    expect(rowActionKeys(wrapper)).toEqual(['detail', 'print-processing', 'pdf-processing']);
    await select('print-spray');
    expect(printDialog().exists()).toBe(false);
  });
});

describe('新建入口和权限', () => {
  it('并列管材、车缝、丝印三个新建入口', async () => {
    const { push } = await open();
    await button(wrapper, '新建管材外发单').trigger('click');
    expect(push).toHaveBeenLastCalledWith('/workshop/outsourcing/tube/new');
    await button(wrapper, '新建车缝外发单').trigger('click');
    expect(push).toHaveBeenLastCalledWith('/workshop/outsourcing/tube/new?category=cutting');
    await button(wrapper, '新建丝印外发单').trigger('click');
    expect(push).toHaveBeenLastCalledWith({ name: 'cut-piece-printing-new' });
  });

  it('丝印专权只提供丝印建单和本人详情，不能打印', async () => {
    permissions.superuser = false;
    permissions.values = ['outsourcing.manage_cutpieceprinting'];
    const { push } = await open({ ...row, detail_access: 'CUT_PIECE_PRINTING' }, '/list?tab=sources');
    expect(api.list).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain('新建丝印外发单');
    for (const label of ['新建管材外发单', '新建车缝外发单', '加工厂管理']) expect(wrapper.text()).not.toContain(label);
    expect(rowActionKeys(wrapper)).toEqual(['detail']);
    await select('detail');
    expect(push).toHaveBeenCalledWith('/workshop/outsourcing/screen-printing/order-1');
  });

  it('只有查看权限时没有新建入口', async () => {
    permissions.superuser = false;
    permissions.values = ['outsourcing.view_outsourcingorder'];
    await open();
    expect(api.list).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).not.toMatch(/新建(管材|车缝|丝印)外发单/);
  });

  it.each([[], ['material_issues.view_metalprocessingsource']])(
    '没有外发单权限时不请求数据（%s）',
    async (...values) => {
      permissions.superuser = false;
      permissions.values = values.filter(Boolean);
      await open();
      expect(api.list).not.toHaveBeenCalled();
      expect(api.options).not.toHaveBeenCalled();
      expect(wrapper.text()).toContain('暂无委外加工查看权限');
    }
  );

  it('后端拒绝时提示没有权限', async () => {
    await open();
    const response = { status: 403, data: {} } as never;
    api.list.mockRejectedValueOnce(new AxiosError('forbidden', undefined, undefined, undefined, response));
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('暂无委外加工查看权限');
    expect(wrapper.text()).not.toContain('WW-001');
  });
});

describe('外发单列表内容', () => {
  it('任务单、材质、颜色按规则显示，多款不冒充单一材质', async () => {
    await open();
    expect(cell('外发单号 / 任务单').text()).toContain('HT-001');
    expect(cell('外发单号 / 任务单').get('a').attributes('href')).toBe('/workshop/outsourcing/tube/order-1');
    expect(cell('产品名称').text()).toContain('材质 PE');
    expect(wrapper.text()).not.toContain('PRODUCT-001');
    expect(wrapper.text()).not.toContain('PLAN-001');
    await reload([{ ...row, product: { product_name: '折叠椅', material: '' } }]);
    expect(cell('产品名称').text()).toContain('材质 —');
    await reload([{ ...row, product_count: 2 }]);
    expect(cell('产品名称').text()).toContain('折叠椅等2款');
    expect(cell('产品名称').text()).toContain('材质 多款');
    expect(cell('订单颜色').text()).toBe('多款');
  });

  it('金额去尾零，未录入、暂缓和 0 分得清', async () => {
    await open();
    expect(cell('计划金额（元）').text()).toBe('12.5');
    for (const [fields, label] of [
      [{ planned_amount: null }, '未录入'],
      [{ planned_amount: '0.00' }, '0'],
      [{ planned_amount: '0.00', fees_deferred: true }, '0'],
      [{ planned_amount: null, fees_deferred: true }, '暂缓']
    ] as const) {
      // eslint-disable-next-line no-await-in-loop
      await reload([{ ...row, ...fields }]);
      expect(cell('计划金额（元）').text()).toBe(label);
    }
  });

  it('全部本厂加工时显示无需外发', async () => {
    await open({ ...row, is_plan: true, dispatch_required: false, bom_quantities: [{ unit: '片', quantity: '2200' }] });
    expect(cell('外发进度').text()).toBe('无需外发');
    expect(wrapper.text()).not.toContain('2,200 片');
  });

  it('外发和入库进度各算各的，不列收发数量', async () => {
    const printing = {
      ...row,
      is_plan: true,
      plan_summary: { dispatch_progress: 70.26, receipt_progress: 60.36, quantity_totals: [] }
    };
    await open(printing);
    expect(cell('外发进度').get('.el-progress').attributes('aria-valuenow')).toBe('70.3');
    expect(cell('外发进度').text()).toBe('70.3%');
    expect(cell('入库进度').text()).toBe('60.4%');
    expect(wrapper.text()).not.toMatch(/183\.75|120 套/);
  });

  it('没有核算依据显示横线，真实的零显示 0%', async () => {
    await open({ ...row, is_plan: true, plan_summary: { receipt_progress: null } });
    expect(cell('入库进度').text()).toBe('—');
    expect(cell('入库进度').find('.el-progress').exists()).toBe(false);
    await reload([{ ...row, is_plan: true, plan_summary: { receipt_progress: '0' } }]);
    expect(cell('入库进度').text()).toBe('0%');
    await reload([row]);
    expect(cell('外发进度').text()).toBe('—');
  });
});

describe('查询', () => {
  it('筛选条件去空格后交给接口，并从第一页开始', async () => {
    await open(row, '/list?page=3&source_group=TUBE_METAL');
    expect(api.list).toHaveBeenCalledWith(expect.objectContaining({ page: 3, source_group: 'TUBE_METAL' }));
    await wrapper.get('.list-search input').setValue(' WF-001 ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(api.list).toHaveBeenLastCalledWith({
      page: 1,
      page_size: 50,
      search: 'WF-001',
      source_group: 'TUBE_METAL',
      status: undefined,
      craft_id: undefined,
      factory_id: undefined
    });
  });

  it('失败后清掉旧数据，可以重试', async () => {
    await open();
    api.list.mockRejectedValueOnce(new Error('offline'));
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('WW-001');
    expect(wrapper.text()).toContain('外发单列表加载失败');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('WW-001');
  });

  it('没有外发单时仍能新建', async () => {
    await open();
    await reload([]);
    expect(wrapper.text()).toContain('暂无外发单');
    expect(wrapper.text()).toContain('共 0 条');
    expect(wrapper.text()).toContain('新建管材外发单');
  });
});
