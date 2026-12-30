import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as assistantApi from '@/api/assistant';
import { fetchPurchaseOrderOptions } from '@/api/purchaseOrders';
import * as api from '@/api/taskOrders';
import type { TaskOrderPage } from '@/types/taskOrder';
import { bomChangeFixture, lastPurchase, lineFixture, pageFixture } from './spec-support';
import TaskOrderView from './index.vue';

const auth = vi.hoisted(() => ({ denied: new Set<string>() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    user: { id: 1, is_superuser: false },
    hasPermission: (code: string) => !auth.denied.has(code),
    moduleCan: (code: string) => !auth.denied.has(code)
  })
}));
vi.mock('@/api/taskOrders');
vi.mock('@/api/assistant');
vi.mock('@/api/purchaseOrders', () => ({
  fetchPurchaseOrderOptions: vi.fn(),
  downloadSupplierPurchaseSheetXlsx: vi.fn()
}));

const names = [
  'purchase-orders',
  'purchase-order-detail',
  'supplier-purchase-sheets',
  'supplier-purchase-sheet-editor',
  'bom-edit',
  'bom-preview'
];
let wrapper: VueWrapper;
let router: Router;

const respond = (data: TaskOrderPage, etag = 'v1') => ({ data, etag });
const httpError = (status: number, message = '') => ({ response: { status, data: { error: { message } } } });

async function open(data = pageFixture(), url = '/purchase-orders/tasks/task-1') {
  vi.mocked(api.openTaskOrder).mockResolvedValue(respond(data));
  vi.mocked(api.fetchTaskOrder).mockResolvedValue(respond(data));
  const blank = { render: () => null };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/purchase-orders/tasks/:taskId', name: 'purchase-task-order', component: blank },
      ...names.map(name => ({ path: `/${name}/:id?/:bomId?`, name, component: blank }))
    ]
  });
  await router.push(url);
  wrapper = mount(TaskOrderView, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}

const button = (text: string) => {
  const found = [...document.querySelectorAll('button')].filter(item => item.textContent?.trim() === text).at(-1);
  if (!found) throw new Error(`没有找到按钮：${text}`);
  return found;
};
async function click(text: string) {
  button(text).click();
  await flushPromises();
}
const dialog = () => document.querySelector('.app-window-dialog')?.textContent ?? '';
/** 物料行，不含分区标题 */
const rows = () => wrapper.findAll('[data-testid="pending-lines"] .el-table__body tbody tr:not(.is-section)');
const rowButton = (row: number, text: string) =>
  rows()
    [row].findAll('button')
    .find(item => item.text() === text)!;
const input = (row: number, testId: string) => rows()[row].get<HTMLInputElement>(`[data-testid="${testId}"] input`);
const bubble = () => [...document.querySelectorAll('.material-attributes-popper')].at(-1)?.textContent ?? '';
const summary = () => wrapper.get('[data-testid="order-summary"]').text().replaceAll(/\s+/g, '');
const complete = (number: number) =>
  lineFixture(number, {
    terms: {
      supplier_id: 'supplier-1',
      delivery_date: '2099-01-05',
      actual_purchase_quantity: '100',
      unit_price: '0.5'
    }
  });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
  auth.denied.clear();
  Element.prototype.scrollIntoView = vi.fn();
  vi.mocked(fetchPurchaseOrderOptions).mockResolvedValue({
    production_tasks: [],
    suppliers: [
      { id: 'supplier-1', supplier_number: 'S1', supplier_name: '甲五金厂', supplier_categories: ['HARDWARE'] },
      { id: 'supplier-2', supplier_number: 'S2', supplier_name: '乙五金厂', supplier_categories: ['HARDWARE'] }
    ],
    currencies: [],
    default_currency_id: 'cny'
  });
});
afterEach(() => {
  wrapper.unmount();
  ElMessage.closeAll();
  document.body.innerHTML = '';
});

describe('打开采购单', () => {
  it('以前买过的，供应商和单价也空着自己填，只带出还没买的量', async () => {
    await open();
    expect(api.openTaskOrder).toHaveBeenCalledExactlyOnceWith('task-1');
    expect(rows()[0].text()).not.toContain('甲五金厂');
    expect(input(0, 'purchase-line-unit-price').element.value).toBe('');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('100');
    expect(input(1, 'purchase-line-unit-price').element.value).toBe('');
    for (const text of ['折叠椅', '50*50*90', '1,200 把']) expect(wrapper.get('header').text()).toContain(text);
  });

  it('物料按分区归类，标题写分区和项数；键盘移动会跳过标题行', async () => {
    const fabric = lineFixture(3);
    fabric.source_snapshot.section_title_snapshot = '面料类';
    await open(pageFixture({ lines: [lineFixture(1), lineFixture(2), fabric] }));
    const sections = wrapper.findAll('[data-testid="pending-lines"] .el-table__body tbody tr.is-section');
    expect(sections.map(row => row.findAll('td')[0].text())).toEqual(['五金类2', '面料类1']);
    expect(rows()[0].findAll('td')[0].text()).toBe('螺丝1');
    const heads = wrapper.findAll('[data-testid="pending-lines"] .el-table__header th').map(cell => cell.text());
    expect(heads.slice(0, 10)).toEqual([
      '分类 / 物料',
      '材质',
      '规格',
      '颜色',
      '建议采购量',
      '供应商',
      '实际采购数量',
      '采购单价',
      '采购交期',
      '金额（元）'
    ]);
    await input(1, 'purchase-line-quantity').trigger('keydown', { key: 'ArrowDown' });
    await flushPromises();
    expect(document.activeElement).toBe(input(2, 'purchase-line-quantity').element);
  });

  it('上次的价格不占表格，填单价或鼠标移上去时才在气泡里显示', async () => {
    await open();
    expect(rows()[0].text()).not.toContain('2026-12-03');
    await input(0, 'purchase-line-unit-price').trigger('focusin');
    await vi.waitFor(() => expect(bubble()).toContain('2026-12-03'));
    for (const text of ['0.03 元/个', '甲五金厂']) expect(bubble()).toContain(text);
    expect(bubble()).not.toContain('其他规格');
  });

  it('上次买的是别的规格，气泡里说明', async () => {
    await open(
      pageFixture({ lines: [lineFixture(1, { last_purchase: { ...lastPurchase, same_specification: false } })] })
    );
    await input(0, 'purchase-line-unit-price').trigger('focusin');
    await vi.waitFor(() => expect(bubble()).toContain('请核对单价'));
  });

  it('自己填过、存下的内容再打开还在', async () => {
    await open(
      pageFixture({
        lines: [
          lineFixture(1, { last_purchase: lastPurchase, terms: { supplier_id: 'supplier-2', unit_price: '0.05' } })
        ]
      })
    );
    expect(rows()[0].text()).toContain('乙五金厂');
    expect(input(0, 'purchase-line-unit-price').element.value).toBe('0.05');
  });

  it('有问题的行、不买的行、BOM 在改的行各归各处，不混在采购明细里', async () => {
    await open(
      pageFixture({
        lines: [
          complete(1),
          lineFixture(2, { skip_reason: 'IN_STOCK' }),
          lineFixture(3, { blocked_reason: '折叠椅：BOM 还没确认' }),
          lineFixture(4, { is_ordered: true })
        ],
        problem_lines: [
          {
            bom_id: 'bom-1',
            bom_line_id: 'bad-1',
            section_title: '塑料类',
            line_number: 3,
            name: '杯圈',
            product_name: '折叠椅',
            reason: '没填用量'
          }
        ]
      })
    );
    expect(rows()).toHaveLength(1);
    const problems = wrapper.get('[data-testid="problem-lines"]').text();
    for (const text of ['杯圈', '没填用量', '螺丝3', '折叠椅：BOM 还没确认']) expect(problems).toContain(text);
    expect(wrapper.get('[data-testid="problem-lines"] a').attributes('href')).toContain('line=bad-1');
    expect(wrapper.get('[data-testid="skipped-lines"]').text()).toContain('有库存');
  });

  it('只有查看权限时只读，不会顺手建采购单', async () => {
    auth.denied.add('procurement.add_purchaseorder');
    await open();
    expect(api.openTaskOrder).not.toHaveBeenCalled();
    expect(api.fetchTaskOrder).toHaveBeenCalledExactlyOnceWith('task-1');
    expect(wrapper.find('.card-foot').exists()).toBe(false);
    expect(input(0, 'purchase-line-quantity').element.disabled).toBe(true);
  });

  it('打不开时说明原因，可以重试', async () => {
    vi.mocked(api.openTaskOrder).mockRejectedValueOnce(httpError(409, '这张任务单还没有确认过的 BOM，不能下采购单。'));
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture()));
    await open();
    wrapper.unmount();
    vi.mocked(api.openTaskOrder).mockReset();
    vi.mocked(api.openTaskOrder).mockRejectedValueOnce(httpError(409, '这张任务单还没有确认过的 BOM，不能下采购单。'));
    wrapper = mount(TaskOrderView, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain('还没有确认过的 BOM');
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture()));
    await click('重新读取');
    expect(rows()).toHaveLength(2);
  });
});

describe('BOM 改过', () => {
  const notice = () => wrapper.find('[data-testid="bom-change-notice"]');

  it('没改过不提示，也没有入口', async () => {
    await open();
    expect(notice().exists()).toBe(false);
    expect(wrapper.text()).not.toContain('BOM 修改记录');
  });

  it('顶部说哪天改过、几处，点查看列出原因、前后数字和已下单的差额', async () => {
    await open(pageFixture({ bom_changes: [bomChangeFixture()] }));
    expect(notice().text()).toContain('BOM 在 12-27 改过，1 处有变化');
    await click('查看');
    for (const text of ['客户改结构', '张工', '每件 2 个', '每件 3 个', '100 个，还差 50 个'])
      expect(dialog()).toContain(text);
  });

  it('点知道了只收起提示，正在填的内容不动；入口还在', async () => {
    await open(pageFixture({ bom_changes: [bomChangeFixture()] }));
    await input(1, 'purchase-line-unit-price').setValue('1.5');
    const seen = [bomChangeFixture({ is_new: false })];
    vi.mocked(api.markBomChangesSeen).mockResolvedValue(respond(pageFixture({ bom_changes: seen }), 'v1'));
    await click('知道了');
    expect(api.markBomChangesSeen).toHaveBeenCalledExactlyOnceWith('task-1', '2026-12-27T09:00:00.123456+08:00');
    expect(notice().exists()).toBe(false);
    expect(input(1, 'purchase-line-unit-price').element.value).toBe('1.5');
    await click('BOM 修改记录');
    expect(dialog()).toContain('客户改结构');
  });

  it('只有查看权限的人看得到提示，不能替采购收起', async () => {
    auth.denied.add('procurement.add_purchaseorder');
    await open(pageFixture({ bom_changes: [bomChangeFixture()] }));
    expect(notice().text()).toContain('查看');
    expect(notice().text()).not.toContain('知道了');
  });

  it('下过单又要补的料，建议采购量是差额，气泡里说明怎么来的', async () => {
    const line = lineFixture(1, {
      required_quantity: '120.0000',
      purchased_quantity: '100.0000',
      remaining_purchase_quantity: '20.0000'
    });
    await open(pageFixture({ lines: [line] }));
    const source = rows()[0].get('.quantity-source-trigger');
    expect(source.text()).toBe('20 个');
    await source.trigger('click');
    await vi.waitFor(() => expect(document.body.textContent).toContain('已下单 100 个，BOM 一共要 120 个'));
  });
});

describe('按分类填供应商和交期', () => {
  const fabric = (number: number) => {
    const line = lineFixture(number);
    line.source_snapshot.section_title_snapshot = '面料类';
    line.source_snapshot.section_type_snapshot = 'FABRIC';
    line.source_snapshot.category_snapshot = '面料';
    line.source_snapshot.part_name_snapshot = '牛津布';
    return line;
  };
  const control = (name: 'ElSelect' | 'ElDatePicker', label: string) =>
    wrapper
      .findAllComponents({ name })
      .find(item => item.props('ariaLabel') === label || item.attributes('aria-label') === label)!;
  const openTwo = () => open(pageFixture({ lines: [lineFixture(1), lineFixture(2), fabric(3)] }));

  it('每个分类行各有供应商和交期，只填自己这一类；顶上不再有批量填写', async () => {
    await openTwo();
    expect(wrapper.text()).not.toContain('批量填写');
    const headings = wrapper.findAll('[data-testid="pending-lines"] .is-section').map(row => row.text());
    for (const [index, title] of ['五金类', '面料类'].entries()) {
      expect(headings[index]).toContain(`统一设置${title}供应商`);
      expect(headings[index]).toContain(`统一设置${title}交期`);
    }
    control('ElSelect', '统一设置五金类供应商').vm.$emit('update:modelValue', 'supplier-2');
    control('ElDatePicker', '统一设置五金类交期').vm.$emit('update:modelValue', '2099-01-05');
    control('ElDatePicker', '统一设置面料类交期').vm.$emit('update:modelValue', '2099-02-08');
    await flushPromises();
    await click('保存');
    expect(vi.mocked(api.saveTaskOrder).mock.lastCall![1].map(line => [line.supplier_id, line.delivery_date])).toEqual([
      ['supplier-2', '2099-01-05'],
      ['supplier-2', '2099-01-05'],
      [null, '2099-02-08']
    ]);
    expect(control('ElSelect', '统一设置五金类供应商').props('modelValue')).toBe('supplier-2');
  });

  it('同一类里各行不一样时空着，只列能供这个分类的供应商', async () => {
    await openTwo();
    control('ElSelect', '统一设置五金类供应商').vm.$emit('update:modelValue', 'supplier-1');
    await flushPromises();
    await rows()[0].get('[aria-label="这 2 行分开选供应商"]').trigger('click');
    rows()[0]
      .get('[data-testid="purchase-line-supplier"]')
      .getComponent({ name: 'ElSelect' })
      .vm.$emit('update:modelValue', 'supplier-2');
    await flushPromises();
    expect(control('ElSelect', '统一设置五金类供应商').props('modelValue')).toBe('');
    const offered = async (label: string) => {
      const select = control('ElSelect', label);
      await select.get('.el-select__wrapper').trigger('click');
      await flushPromises();
      return select.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'));
    };
    expect(await offered('统一设置五金类供应商')).toEqual(['甲五金厂', '乙五金厂']);
    expect(await offered('统一设置面料类供应商')).toEqual([]);
  });

  it('只能看的人没有整类填写', async () => {
    auth.denied.add('procurement.add_purchaseorder');
    await openTwo();
    expect(control('ElSelect', '统一设置五金类供应商')).toBeUndefined();
  });
});

describe('填写和保存', () => {
  it('没填全也能保存，只交填了的内容', async () => {
    await open();
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture(), 'v2'));
    await input(1, 'purchase-line-unit-price').setValue('1.5');
    await click('保存');
    const [taskId, lines, etag] = vi.mocked(api.saveTaskOrder).mock.calls[0];
    expect([taskId, etag]).toEqual(['task-1', 'v1']);
    expect(lines[1]).toMatchObject({ id: 'line-2', supplier_id: null, unit_price: '1.5', delivery_date: null });
  });

  it('数量填错格式时不保存，说明是哪个料', async () => {
    await open();
    await input(0, 'purchase-line-quantity').setValue('一百');
    await click('保存');
    expect(api.saveTaskOrder).not.toHaveBeenCalled();
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('「螺丝1」数量要大于 0');
  });

  it('别人改过这张单时读最新的，正在填的内容留着', async () => {
    await open();
    await input(1, 'purchase-line-unit-price').setValue('1.5');
    vi.mocked(api.saveTaskOrder).mockRejectedValueOnce(httpError(412));
    vi.mocked(api.openTaskOrder).mockResolvedValue(respond(pageFixture(), 'v9'));
    await click('保存');
    expect(input(1, 'purchase-line-unit-price').element.value).toBe('1.5');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('你填的还在');
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture(), 'v10'));
    await click('保存');
    expect(vi.mocked(api.saveTaskOrder).mock.lastCall![2]).toBe('v9');
  });

  it('这行不买要选原因，可以撤销', async () => {
    await open();
    const skipped = pageFixture({ lines: [lineFixture(1, { skip_reason: 'BOUGHT_OFFLINE' }), lineFixture(2)] });
    vi.mocked(api.skipTaskOrderLines).mockResolvedValue(respond(skipped, 'v2'));
    await rowButton(0, '不买').trigger('click');
    [...document.querySelectorAll<HTMLElement>('.el-radio')]
      .find(item => item.textContent?.includes('线下已买'))!
      .click();
    await click('确定不买');
    expect(api.skipTaskOrderLines).toHaveBeenLastCalledWith(
      'task-1',
      { line_ids: ['line-1'], reason: 'BOUGHT_OFFLINE' },
      'v1'
    );
    expect(rows()).toHaveLength(1);
    await click('撤销');
    expect(api.skipTaskOrderLines).toHaveBeenLastCalledWith('task-1', { line_ids: ['line-1'], reason: '' }, 'v2');
  });
});

describe('整个分类一起标', () => {
  const pipe = (number: number, changes = {}) => {
    const line = lineFixture(number, changes);
    line.source_snapshot.section_title_snapshot = '管材类';
    return line;
  };

  it('只标这个分类的，再买一些的那样不算；标完移走，别的分类不动', async () => {
    const extra = pipe(3, { is_ordered: true, terms: { extra: true } });
    await open(pageFixture({ lines: [pipe(1), pipe(2), extra, lineFixture(4)] }));
    const left = [pipe(1, { skip_reason: 'SUPPLIED' }), pipe(2, { skip_reason: 'SUPPLIED' }), extra, lineFixture(4)];
    vi.mocked(api.skipTaskOrderLines).mockResolvedValue(respond(pageFixture({ lines: left }), 'v2'));
    await click('管材都不买');
    expect(dialog()).toContain('管材都不买');
    expect(dialog()).toContain('管材这 2 样就不用再下单');
    [...document.querySelectorAll<HTMLElement>('.el-radio')]
      .find(item => item.textContent?.includes('客供或外供'))!
      .click();
    await click('确定不买');
    expect(api.skipTaskOrderLines).toHaveBeenCalledExactlyOnceWith(
      'task-1',
      { line_ids: ['line-1', 'line-2'], reason: 'SUPPLIED' },
      'v1'
    );
    expect(wrapper.text()).not.toContain('管材都不买');
  });

  it('整类都有问题：选一次原因，全部移到先不能下单', async () => {
    await open(pageFixture({ lines: [pipe(1), pipe(2), lineFixture(4)] }));
    const marked = { problem_reason: 'QUANTITY', problem_text: '用量不对' };
    vi.mocked(api.flagTaskOrderLines).mockResolvedValue(
      respond(pageFixture({ lines: [pipe(1, marked), pipe(2, marked), lineFixture(4)] }), 'v2')
    );
    await click('管材都有问题');
    expect(dialog()).toContain('管材这 2 样先不下单');
    await click('确定');
    expect(api.flagTaskOrderLines).toHaveBeenCalledExactlyOnceWith(
      'task-1',
      { line_ids: ['line-1', 'line-2'], reason: 'QUANTITY', note: '' },
      'v1'
    );
    expect(rows()).toHaveLength(1);
  });
});

describe('标有问题', () => {
  it('选原因、可以补一句，标完移到先不能下单的物料，其他照常；撤销后回来', async () => {
    await open();
    const line = lineFixture(1, { problem_reason: 'SPECIFICATION', problem_text: '规格没法下单。没有这个长度' });
    vi.mocked(api.flagTaskOrderLines).mockResolvedValue(respond(pageFixture({ lines: [line, lineFixture(2)] }), 'v2'));
    await rowButton(0, '有问题').trigger('click');
    await flushPromises();
    expect(dialog()).toContain('有问题：螺丝1');
    [...document.querySelectorAll<HTMLElement>('.el-radio')]
      .find(item => item.textContent?.includes('规格没法下单'))!
      .click();
    const note = document.querySelector<HTMLInputElement>('.app-window-dialog input[aria-label="说明"]')!;
    note.value = ' 没有这个长度 ';
    note.dispatchEvent(new Event('input'));
    await flushPromises();
    await click('确定');
    expect(api.flagTaskOrderLines).toHaveBeenLastCalledWith(
      'task-1',
      { line_ids: ['line-1'], reason: 'SPECIFICATION', note: '没有这个长度' },
      'v1'
    );
    expect(rows()).toHaveLength(1);
    const problems = wrapper.get('[data-testid="problem-lines"]').text();
    expect(problems).toContain('采购标记：规格没法下单。没有这个长度');

    vi.mocked(api.flagTaskOrderLines).mockResolvedValue(respond(pageFixture(), 'v3'));
    await click('撤销');
    expect(api.flagTaskOrderLines).toHaveBeenLastCalledWith(
      'task-1',
      { line_ids: ['line-1'], reason: '', note: '' },
      'v2'
    );
    expect(rows()).toHaveLength(2);
  });
});

describe('相同的合成一格', () => {
  /** 三样五金：1、3 材质和规格都一样，2 只有材质一样；第 4 样在别的分区 */
  const alike = () => {
    const lines = [1, 2, 3, 4].map(number => lineFixture(number));
    lines.forEach((line, index) => {
      line.source_snapshot.material_snapshot = '碳钢';
      line.source_snapshot.specification_snapshot = ['M6', 'M8', 'M6', 'M6'][index];
    });
    lines[3].source_snapshot.section_title_snapshot = '塑料件类';
    return pageFixture({ lines });
  };
  const heads = () => wrapper.findAll('[data-testid="pending-lines"] .el-table__header th').map(cell => cell.text());
  /** 某一列从上到下：内容、占几行，括住左边几行的加 }，分到右边几行的加 { */
  const column = (label: string) => {
    const className = wrapper
      .findAll('[data-testid="pending-lines"] .el-table__header th')
      [heads().indexOf(label)].classes()
      .find(name => /^el-table_\d+_column_\d+$/.test(name))!;
    return rows().flatMap(row => {
      const cell = row.find<HTMLTableCellElement>(`td.${className}`);
      if (!cell.exists()) return [];
      const brace = cell.find('.right-brace');
      const mark = brace.exists() && brace.classes('is-reverse') ? '{' : '}';
      return `${cell.text()} ${cell.element.rowSpan}${brace.exists() ? mark : ''}`;
    });
  };
  const saved = async () => {
    await click('保存');
    return vi.mocked(api.saveTaskOrder).mock.lastCall![1].map(line => [line.id, line.supplier_id]);
  };
  const supplierCells = () => wrapper.findAll('[data-testid="purchase-line-supplier"]');
  const pick = async (cell: number, supplier: string) => {
    const select = supplierCells()[cell].getComponent({ name: 'ElSelect' });
    select.vm.$emit('update:modelValue', supplier);
    select.vm.$emit('change', supplier);
    await flushPromises();
  };

  /** 每行：品名、材质、规格、颜色 */
  const section = (title: string, contents: string[][]) =>
    contents.map(([name, material, specification, color], index) => {
      const line = lineFixture(index + 1);
      Object.assign(line.source_snapshot, {
        section_title_snapshot: title,
        part_name_snapshot: name,
        material_snapshot: material,
        specification_snapshot: specification,
        color_snapshot: color
      });
      return line;
    });

  it('五金和管材：品名、规格各行写各行的，材质一样的合成一格', async () => {
    await open(alike());
    expect(column('分类 / 物料')).toEqual(['螺丝1 1', '螺丝3 1', '螺丝2 1', '螺丝4 1']);
    expect(column('材质')).toEqual(['碳钢 3}', '碳钢 1']);
    expect(column('规格')).toEqual(['M6 1', 'M6 1', 'M8 1', 'M6 1']);
  });

  it('塑料件：材质各行写各行的，规格一样的排到一起合成一格；规格未知的不算一样', async () => {
    const contents = [
      ['内塞', 'PP', '配 25 管'],
      ['垫片', 'PP', '未知'],
      ['脚塞', 'PE', '配 25 管'],
      ['垫柱', 'PP', '未知']
    ];
    await open(pageFixture({ lines: section('塑料件类', contents) }));
    expect(column('分类 / 物料')).toEqual(['内塞 1', '脚塞 1', '垫片 1', '垫柱 1']);
    expect(column('材质')).toEqual(['PP 1', 'PE 1', 'PP 1', 'PP 1']);
    expect(column('规格')).toEqual(['配 25 管 2}', '未知 1', '未知 1']);
  });

  it('面料：品名、材质、规格从左往右越分越细，括号朝右；颜色各行写各行的', async () => {
    const contents = [
      ['布料', 'PE', '1.6'],
      ['布料', 'PU', '1.5'],
      ['布料', 'PE', '1.5'],
      ['布料', 'PE', '1.6']
    ];
    await open(pageFixture({ lines: section('面料类', contents) }));
    expect(column('分类 / 物料')).toEqual(['布料 4{']);
    expect(column('材质')).toEqual(['PE 3{', 'PU 1']);
    expect(column('规格')).toEqual(['1.6 2{', '1.5 1', '1.5 1']);
    expect(column('颜色')).toHaveLength(4);
  });

  it('两种材质的料配成一套，放在两种材质的交界处，合好的材质不会拆散', async () => {
    const lines = section('五金类', [
      ['长铁片', '铁', 'M1'],
      ['短铁片', '铁', 'M2'],
      ['三角铁', '铁', 'M3'],
      ['螺母', '碳钢', 'M4'],
      ['螺丝', '碳钢', 'M5']
    ]);
    const pricing = { anchor_id: 'line-1', quantity: 100, unit_price: '1.0000' };
    for (const index of [0, 4]) lines[index].terms = { supplier_id: 'supplier-1', set_pricing: pricing };
    await open(pageFixture({ lines }));
    expect(column('分类 / 物料')).toEqual(['短铁片 1', '三角铁 1', '长铁片 1', '螺丝 1', '螺母 1']);
    expect(column('材质')).toEqual(['铁 3}', '碳钢 2}']);
    expect(wrapper.get('[data-testid="set-price"]').element.closest('td')!.rowSpan).toBe(2);
  });

  it('供应商默认一行一格，填了几行一样的也不合；整个分类都一样了才合成一格', async () => {
    await open(alike());
    expect(supplierCells()).toHaveLength(4);
    await pick(0, 'supplier-1');
    await pick(1, 'supplier-1');
    expect(supplierCells()).toHaveLength(4);
    expect((await saved()).map(([, supplier]) => supplier)).toEqual(['supplier-1', 'supplier-1', null, null]);
    await pick(2, 'supplier-1');
    expect(supplierCells()).toHaveLength(2);
    expect(supplierCells()[0].element.closest('td')!.rowSpan).toBe(3);
  });

  it('用分类统一设置就合成一格，点“分开选”后又各填各的', async () => {
    await open(alike());
    const unify = async () => {
      wrapper
        .findAllComponents({ name: 'ElSelect' })
        .find(item => item.props('ariaLabel') === '统一设置五金类供应商')!
        .vm.$emit('update:modelValue', 'supplier-1');
      await flushPromises();
    };
    await unify();
    expect(supplierCells()).toHaveLength(2);
    await wrapper.get('[aria-label="这 3 行分开选供应商"]').trigger('click');
    expect(supplierCells()).toHaveLength(4);
    await pick(1, 'supplier-2');
    expect((await saved()).map(([, supplier]) => supplier)).toEqual(['supplier-1', 'supplier-2', 'supplier-1', null]);
    await unify();
    expect(supplierCells()).toHaveLength(2);
  });

  it('交期也一样：没填时一行一格，整个分类填成同一天才合成一格', async () => {
    await open(alike());
    const dayCells = () => wrapper.findAll('[data-testid="purchase-line-delivery-date"]').length;
    expect(dayCells()).toBe(4);
    wrapper
      .findAllComponents({ name: 'ElDatePicker' })
      .find(item => item.props('ariaLabel') === '统一设置五金类交期')!
      .vm.$emit('update:modelValue', '2099-01-05');
    await flushPromises();
    expect(dayCells()).toBe(2);
  });

  it('在供应商上一直按回车，一格一格往下填，整类填成一样后光标留在合并的格子里', async () => {
    await open(alike());
    await pick(0, 'supplier-1');
    for (const index of [0, 1]) {
      await input(index, 'purchase-line-supplier').trigger('keydown', { key: 'Enter' });
      await flushPromises();
    }
    expect(supplierCells()[0].element.closest('td')!.rowSpan).toBe(3);
    expect(document.activeElement).toBe(input(0, 'purchase-line-supplier').element);
    await input(0, 'purchase-line-supplier').trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect((await saved()).map(([, supplier]) => supplier)).toEqual(Array.from({ length: 4 }, () => 'supplier-1'));
  });
});

describe('按套计价', () => {
  const plastic = (number: number, changes: Parameters<typeof lineFixture>[1] = {}) => {
    const line = lineFixture(number, changes);
    line.source_snapshot.section_title_snapshot = '塑料件类';
    return line;
  };
  const pricing = { anchor_id: 'line-2', quantity: 1200, unit_price: '1.6100' };
  const inSet = { terms: { supplier_id: 'supplier-1', actual_purchase_quantity: '100', set_pricing: pricing } };
  /** 三样五金、两样塑料件；第 2、4 样是一套，由第 2 样发起 */
  const withSet = () => {
    const lines = [lineFixture(1), lineFixture(2, inSet), lineFixture(3), plastic(4, inSet), plastic(5)];
    // 规格各不相同，除了这一套，别的行不会合并
    for (const line of lines) line.source_snapshot.specification_snapshot = `M${line.line_number}`;
    return pageFixture({ lines });
  };
  const outline = () =>
    wrapper
      .findAll('[data-testid="pending-lines"] .el-table__body tbody tr')
      .map(row => row.findAll('td')[0].text().replaceAll(/\s+/g, ' '));
  const tick = async (name: string) => {
    [...document.querySelectorAll<HTMLElement>('.materials .el-checkbox')]
      .find(item => item.textContent?.includes(name))!
      .click();
    await flushPromises();
  };

  it('一套的料排到一起用右括号括住，单价、交期、金额合成一格；跨分区的写明原来的分区', async () => {
    await open(withSet());
    expect(outline()).toEqual(['五金类4', '螺丝1', '螺丝2', '螺丝4 塑料件类', '螺丝3', '塑料件类1', '螺丝5']);
    expect(wrapper.findAll('.right-brace:has(+ [data-testid="set-price"])')).toHaveLength(1);
    const price = wrapper.get('[data-testid="set-price"]');
    expect(price.text()).toBe('1.61 元/套× 1,200 套');
    expect(price.element.closest('td')!.rowSpan).toBe(2);
    expect(rows()[1].get('[data-testid="purchase-line-amount"]').text()).toBe('1,932.00');
    expect(rows()[1].get('[data-testid="purchase-line-delivery-date"]').element.closest('td')!.rowSpan).toBe(2);
    expect(rows()[2].find('[data-testid="purchase-line-delivery-date"]').exists()).toBe(false);
    expect(rows()[2].find('[data-testid="purchase-line-quantity"]').exists()).toBe(true);
  });

  const openSetDialog = async (row: number) => {
    await rows()[row].get('.pricing-unit').trigger('click');
    await vi.waitFor(() => document.querySelector<HTMLElement>('[data-testid="purchase-pricing-by-set"]')!.click());
    await flushPromises();
  };
  const choices = () =>
    [...document.querySelectorAll('.materials .part-description strong')].map(item => item.textContent);

  it('选了下面的料，应用后挪到发起的那一行旁边；拆开后回到原来的位置', async () => {
    await open(pageFixture({ lines: [lineFixture(1), lineFixture(2), lineFixture(3), lineFixture(4), plastic(5)] }));
    const original = outline();
    await openSetDialog(1);
    await tick('螺丝4');
    const price = document.querySelector<HTMLInputElement>('input[aria-label="每套单价"]')!;
    price.value = '2.5';
    price.dispatchEvent(new Event('input', { bubbles: true }));
    await flushPromises();
    await click('应用套价');
    expect(outline()).toEqual(['五金类4', '螺丝1', '螺丝2', '螺丝4', '螺丝3', '塑料件类1', '螺丝5']);
    await wrapper.get('[data-testid="set-price"]').trigger('click');
    await flushPromises();
    await click('拆开计价');
    expect(outline()).toEqual(original);
    expect(wrapper.find('[data-testid="set-price"]').exists()).toBe(false);
  });

  it.each([
    { row: 0, listed: ['螺丝1', '螺丝2'], title: '关联部件（五金类）', alone: false },
    { row: 2, listed: ['螺丝4'], title: '关联部件（塑料件类）', alone: true }
  ])('只列同一个分类的料：$title，只有一样时说明配不成一套', async ({ row, listed, title, alone }) => {
    await open(pageFixture({ lines: [lineFixture(1), lineFixture(2), plastic(4)] }));
    await openSetDialog(row);
    expect(choices()).toEqual(listed);
    expect(dialog()).toContain(title);
    expect(dialog().includes('里只有这一样，配不成一套。')).toBe(alone);
  });

  it('以前跨分类配好的一套，打开时里面的料都在', async () => {
    await open(withSet());
    await wrapper.get('[data-testid="set-price"]').trigger('click');
    await flushPromises();
    expect(choices()).toEqual(['螺丝1', '螺丝2', '螺丝4', '螺丝3']);
  });

  it('键盘上下移动把合并的交期当一格', async () => {
    await open(withSet());
    const move = async (row: number, key: string) => {
      await input(row, 'purchase-line-delivery-date').trigger('keydown', { key });
      await flushPromises();
    };
    await move(0, 'ArrowDown');
    expect(document.activeElement).toBe(input(1, 'purchase-line-delivery-date').element);
    await move(1, 'ArrowDown');
    expect(document.activeElement).toBe(input(3, 'purchase-line-delivery-date').element);
    await move(3, 'ArrowUp');
    expect(document.activeElement).toBe(input(1, 'purchase-line-delivery-date').element);
  });

  it('一套里有一样标了有问题，剩下的那样也退回自己的单价', async () => {
    await open(withSet());
    const flagged = lineFixture(2, { problem_reason: 'QUANTITY', problem_text: '用量不对' });
    const left = [lineFixture(1), flagged, lineFixture(3), plastic(4), plastic(5)];
    vi.mocked(api.flagTaskOrderLines).mockResolvedValue(respond(pageFixture({ lines: left }), 'v2'));
    await rowButton(1, '有问题').trigger('click');
    await flushPromises();
    await click('确定');
    expect(outline()).toEqual(['五金类2', '螺丝1', '螺丝3', '塑料件类2', '螺丝4', '螺丝5']);
    expect(wrapper.find('[data-testid="set-price"]').exists()).toBe(false);
  });

  it('一套里只剩一样要买时，退回自己的单价', async () => {
    await open(withSet());
    const left = [lineFixture(1), lineFixture(2, { skip_reason: 'IN_STOCK' }), lineFixture(3), plastic(4), plastic(5)];
    vi.mocked(api.skipTaskOrderLines).mockResolvedValue(respond(pageFixture({ lines: left }), 'v2'));
    await rowButton(1, '不买').trigger('click');
    await flushPromises();
    [...document.querySelectorAll<HTMLElement>('.el-radio')]
      .find(item => item.textContent?.includes('有库存'))!
      .click();
    await click('确定不买');
    expect(outline()).toEqual(['五金类2', '螺丝1', '螺丝3', '塑料件类2', '螺丝4', '螺丝5']);
    expect(wrapper.find('[data-testid="set-price"]').exists()).toBe(false);
    expect(input(2, 'purchase-line-unit-price').element.value).toBe('');
  });
});

describe('下单', () => {
  const twoLines = () => pageFixture({ lines: [complete(1), lineFixture(2)] });
  const placed = () =>
    pageFixture({
      lines: [lineFixture(1, { is_ordered: true }), lineFixture(2)],
      suppliers: [
        {
          purchase_order_id: 'order-1',
          order_number: 'CGDD-1',
          supplier_id: 'supplier-1',
          supplier_name: '甲五金厂',
          line_count: 1,
          total_amount: '50.0000',
          ordered_at: '2026-12-25T10:00:00+08:00',
          delivery_date: '2099-01-05',
          waiting_line_count: 1,
          sheet_id: 'sheet-1',
          sheet_status: 'PUBLISHED'
        }
      ],
      placed_order_id: 'order-1'
    });

  it('一行都没填全时不弹窗，直接说差什么', async () => {
    await open();
    await click('下单');
    expect(dialog()).toBe('');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('供应商、数量、单价、交期');
  });

  it('弹窗按供应商列行数和金额，确认后只下填全的行，停在已下单', async () => {
    await open(twoLines());
    expect(summary()).toBe('可以下单1项，合计¥50.00；还有1项没填全，留着下次再下');
    await click('下单');
    expect(dialog()).toContain('下单给 1 家供应商');
    expect(dialog()).toContain('¥50.00');
    expect(document.querySelector('[data-testid="place-rest"]')!.textContent).toContain(
      '还有 1 项没填全，留着下次再下：螺丝2'
    );
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('确认下单');
    expect(api.placeTaskOrder).toHaveBeenCalledExactlyOnceWith(
      'task-1',
      expect.objectContaining({ line_ids: ['line-1'], currency_id: 'cny', publish: true }),
      'v1'
    );
    const suppliers = wrapper.get('[data-testid="ordered-suppliers"]').text();
    expect(suppliers).toContain('还有 1 项没到');
    expect(suppliers).toContain('导出');
    expect(rows()).toHaveLength(1);
  });

  it('先看采购表再下单：只生成草稿，直接打开那张采购表', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('先看采购表再下单');
    expect(vi.mocked(api.placeTaskOrder).mock.calls[0][1].publish).toBe(false);
    expect(router.currentRoute.value).toMatchObject({
      name: 'supplier-purchase-sheet-editor',
      params: { id: 'sheet-1' }
    });
  });

  it('没收到结果时只能原样再试，用同一个请求号', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockRejectedValueOnce(new Error('网络中断'));
    await click('确认下单');
    expect(dialog()).toContain('可能已经下成功');
    expect(() => button('取消')).toThrow();
    vi.mocked(api.placeTaskOrder).mockResolvedValue(respond(placed(), 'v2'));
    await click('再试一次');
    const [first, second] = vi.mocked(api.placeTaskOrder).mock.calls;
    expect(second[1]).toEqual(first[1]);
  });

  it('BOM 刚改过时关掉弹窗、读最新内容，请他核对', async () => {
    await open(twoLines());
    await click('下单');
    vi.mocked(api.placeTaskOrder).mockRejectedValueOnce(
      httpError(409, 'BOM 刚刚改过，待下单的行有变化，请刷新后核对再下单。')
    );
    vi.mocked(api.openTaskOrder).mockResolvedValue(
      respond(
        pageFixture({
          lines: [lineFixture(1, { required_quantity: '120.0000', remaining_purchase_quantity: '120.0000' })]
        }),
        'v5'
      )
    );
    await click('确认下单');
    expect(dialog()).toBe('');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('120');
    expect(wrapper.get('.card-foot [role="alert"]').text()).toContain('BOM 刚刚改过');
  });

  it('没有下单权限时只能保存', async () => {
    auth.denied.add('procurement.submit_purchaseorder');
    await open(twoLines());
    expect(() => button('下单')).toThrow();
    expect(button('保存')).toBeTruthy();
  });

  it('买够的料可以再买一些，数量空着自己填', async () => {
    await open(pageFixture({ lines: [lineFixture(1, { is_ordered: true, last_purchase: lastPurchase })] }));
    expect(rows()).toHaveLength(0);
    await click('再买一些');
    document.querySelector<HTMLElement>('.buy-more input')!.click();
    await flushPromises();
    await click('加到采购明细');
    expect(input(0, 'purchase-line-quantity').element.value).toBe('');
    vi.mocked(api.saveTaskOrder).mockResolvedValue(respond(pageFixture()));
    await click('保存');
    expect(vi.mocked(api.saveTaskOrder).mock.calls[0][1][0]).toMatchObject({ id: 'line-1', extra: true });
  });
});

describe('标为已采购', () => {
  it('标过的单只读，可以撤销', async () => {
    await open(pageFixture({ closed: 'OFFLINE' }));
    expect(wrapper.find('.card-foot').exists()).toBe(false);
    vi.mocked(api.setTaskOffline).mockResolvedValue(respond(pageFixture(), 'v2'));
    await click('撤销已采购');
    expect(api.setTaskOffline).toHaveBeenCalledExactlyOnceWith('task-1', false);
    expect(button('下单')).toBeTruthy();
  });
});

describe('智能体备好的内容', () => {
  const draft = (changes = {}) => ({
    id: 'd1',
    form: 'PURCHASE' as const,
    task_number: 'RW-2601',
    path: '',
    lines: [{ key: 'bom-line-2', name: '螺丝2', unit: '个', quantity: '30', delivery_date: '2099-12-30' }],
    skipped: [],
    notes: [],
    problem: '',
    ...changes
  });
  const url = '/purchase-orders/tasks/task-1?assistant_draft=d1';

  it('按 BOM 行认出是采购单里的哪一行，填数量和交期并标出来', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft() as never);
    await open(pageFixture(), url);
    expect(input(1, 'purchase-line-quantity').element.value).toBe('30');
    expect(input(1, 'purchase-line-delivery-date').element.value).toBe('2099-12-30');
    expect(rows()[1].findAll('.is-assistant-filled').length).toBeGreaterThan(1);
    expect(rows()[0].find('.is-assistant-filled').exists()).toBe(false);
    expect(wrapper.get('[data-testid="assistant-draft-notice"]').text()).toContain('选了 1 种料');
  });

  it('不是这张任务单的不填', async () => {
    vi.mocked(assistantApi.fetchDraft).mockResolvedValue(draft({ task_number: 'RW-9' }) as never);
    await open(pageFixture(), url);
    expect(input(1, 'purchase-line-quantity').element.value).toBe('100');
    expect(wrapper.get('[data-testid="assistant-draft-notice"]').text()).toContain('不是这张任务单的');
  });
});
