import { h } from 'vue';
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import { RouterView, createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import ElementPlus, { ElOption, ElSelect } from 'element-plus';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import * as kindApi from '@/api/packagingKinds';
import * as api from '@/api/purchaseGroups';
import { pageInstanceKey } from '@/utils/pageInstanceKey';
import { createPageTab } from '@/utils/pageTabs';
import type { PackagingPurchaseSource, PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import PackagingForm from './index.vue';

vi.mock('@/api/purchaseGroups', () => ({
  fetchPackagingPurchaseOptions: vi.fn(),
  fetchPackagingPurchaseSourcePage: vi.fn(),
  preparePackagingPurchase: vi.fn(),
  preparePackagingPurchasePage: vi.fn(),
  fetchPackagingPurchasePage: vi.fn(),
  writePackagingPurchasePage: vi.fn(),
  writePackagingRequirement: vi.fn(),
  addPackagingMaterialOption: vi.fn(),
  fetchPackagingMaterials: vi.fn(),
  fetchPackagingMaterial: vi.fn(),
  fetchPackagingMaterialOptions: vi.fn()
}));
vi.mock('@/api/packagingKinds', () => ({
  fetchPackagingKinds: vi.fn(),
  skipPackagingKind: vi.fn(),
  savePackagingKinds: vi.fn()
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (code: string) => code === 'procurement.manage_packagingpurchase'
  })
}));

const session = '7956a29d-8392-45d0-ab6d-d5742c5953df';
const sources: PackagingPurchaseSource[] = [
  ['one', 'a'],
  ['one', 'b'],
  ['two', 'c']
].map(([task, bom]) => ({
  production_task_id: task!,
  task_number: `HT-${task}`,
  bom_id: `bom-${bom}`,
  bom_number: `BOM-${bom}`,
  product_name: '测试折叠椅',
  source_revision: `revision-${bom}`
}));
const suppliers = [
  {
    id: 'box-vendor',
    supplier_number: 'GYS00001',
    supplier_name: '纸箱供应商',
    supplier_categories: ['PACKAGING'] as const
  }
];

function group(task: string, saved = false): PurchaseGroup {
  const groupSource = {
    product_line_id_snapshot: `product-${task}`,
    source_bom_id_snapshot: `bom-${task}`
  };
  const quantitySource = {
    source_bom_line_id_snapshot: `bom-line-${task}`,
    required_quantity: '20',
    source_unit_text: '个'
  };
  const source: PurchaseGroupProgressLine = {
    ...quantitySource,
    id: `line-${task}`,
    line_number: 1,
    product_line_id_snapshot: groupSource.product_line_id_snapshot,
    remaining_purchase_quantity: saved ? '0' : '20',
    purchased_quantity: '0',
    accepted_quantity: '0',
    progress_percent: '0',
    is_satisfied: false,
    compatibility_issues: [],
    source_snapshot: {
      ...quantitySource,
      bom_id: groupSource.source_bom_id_snapshot,
      bom_line_id: quantitySource.source_bom_line_id_snapshot,
      product_line_id_snapshot: groupSource.product_line_id_snapshot,
      product_name_snapshot: '测试折叠椅',
      bom_number_snapshot: `BOM-${task}`,
      product_number_snapshot: '',
      product_code_snapshot: '',
      product_specification_snapshot: '',
      section_type_snapshot: 'PACKAGING',
      section_title_snapshot: '包材类',
      category_snapshot: '包材',
      source_quantity_field: '',
      source_quantity_text: '20',
      quantity_parse_status: 'READY',
      calculation_snapshot: {},
      part_name_snapshot: `纸箱-${task}`,
      material_snapshot: '纸箱',
      raw_material_snapshot: '',
      specification_snapshot: '20×30',
      material_attributes_snapshot: {
        fields: [
          { key: 'material', label: '材质', value: '瓦楞纸' },
          { key: 'size', label: '尺寸', value: '20×30' },
          { key: 'color', label: '颜色', value: '白色' },
          { key: 'printing', label: '印刷版本', value: '客户版 A' }
        ]
      }
    }
  };
  return {
    ...groupSource,
    id: `group-${task}`,
    group_number: `CGZD-${task}`,
    production_task_id: task,
    production_task_number_snapshot: `HT-${task}`,
    sales_order_number_snapshot: '',
    customer_name_snapshot: '',
    source_revision: `revision-${task}`,
    compatibility_issues: [],
    created_at: '2026-11-24T01:00:00Z',
    updated_at: '2026-11-24T01:00:00Z',
    progress: {
      status: 'PENDING',
      lines: [source],
      external_supply_line_ids: [],
      line_count: 1,
      satisfied_line_count: 0
    },
    batch_page: {
      current_batch_number: saved ? 1 : null,
      next_batch_number: 2,
      submitted_line_ids: saved ? [source.id] : [],
      draft_orders: saved
        ? [{ id: 'draft-1', order_number: 'CGDD-1', suppliers: ['纸箱供应商'], line_count: 1, total_amount: '40' }]
        : []
    },
    products: [
      {
        product_line_id: groupSource.product_line_id_snapshot,
        product_name: '测试折叠椅',
        specification: '折叠',
        material: '',
        color_card: '',
        color_name: '红色',
        color_code: '',
        order_quantity: '1000',
        order_unit: '套'
      }
    ],
    batches: saved
      ? [
          {
            id: 'draft-1',
            batch_session_id: session,
            batch_number: 1,
            batch_type: 'SUPPLEMENT',
            status: 'DRAFT',
            order_number: 'CGDD-1',
            currency_code_snapshot: 'CNY',
            total_amount: '40'
          }
        ]
      : []
  };
}

let wrapper: VueWrapper | undefined;
beforeAll(() =>
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    }
  )
);
afterAll(() => vi.unstubAllGlobals());
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
});

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(kindApi.fetchPackagingKinds).mockResolvedValue({ kinds: [], tasks: [] });
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({ data: sources, unavailable_products: [] });
  vi.mocked(api.fetchPackagingPurchaseOptions).mockResolvedValue({
    suppliers: suppliers.map(supplier => ({ ...supplier, supplier_categories: [...supplier.supplier_categories] })),
    currencies: [{ id: 'cny', code: 'CNY', name: '人民币', symbol: '¥' }],
    default_currency_id: 'cny',
    production_tasks: []
  });
  vi.mocked(api.preparePackagingPurchase).mockImplementation(async selected =>
    [...new Set(selected.map(source => source.production_task_id))].map(task => group(task))
  );
  vi.mocked(api.preparePackagingPurchasePage).mockImplementation(async (selected, kept) => ({
    groups: [
      ...new Set([...kept.map(id => id.slice('group-'.length)), ...selected.map(source => source.production_task_id)])
    ].map(task => group(task)),
    etag: '"page-etag"'
  }));
  vi.mocked(api.fetchPackagingPurchasePage).mockImplementation(async ids => ({
    groups: ids.map(id => group(id.slice('group-'.length))),
    etag: '"page-etag"'
  }));
});

async function open(path = '/packaging-purchases/new') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { name: 'packaging-purchase-create', path: '/packaging-purchases/new', component: PackagingForm },
      { name: 'packaging-purchase-batch', path: '/packaging-purchases/batch', component: PackagingForm },
      { name: 'supplier-purchase-sheets', path: '/supplier-sheets', component: { template: '<div />' } },
      { name: 'packaging-purchases', path: '/packaging-purchases', component: { template: '<div />' } }
    ]
  });
  await router.push(path);
  wrapper = mount(
    {
      setup: () => () => h(RouterView, { key: pageInstanceKey(router.currentRoute.value, 'buyer') })
    },
    {
      global: {
        plugins: [router, createPinia(), ElementPlus],
        stubs: { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' } }
      }
    }
  );
  await flushPromises();
  return { router, page: wrapper };
}

const selectNamed = (page: VueWrapper, label: string) =>
  page.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!;
const taskSelect = (page: VueWrapper) => selectNamed(page, '生产任务单');
const materialTable = (page: VueWrapper) => page.get('[data-testid="packaging-material-table"]');

async function choose(page: VueWrapper, tasks: string[]) {
  taskSelect(page).vm.$emit('change', tasks);
  await flushPromises();
}

it('按任务带入所有款，已建的需求续用原单，新增产品使用自己的 BOM', async () => {
  const mixed = sources.map((source, index) => ({
    ...source,
    existing_purchase_group_id: index === 1 ? null : `group-${source.production_task_id}`
  }));
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({ data: mixed, unavailable_products: [] });
  const { page } = await open();
  const select = taskSelect(page);
  expect(select.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'))).toEqual(['one']);
  await choose(page, ['one']);
  expect(api.preparePackagingPurchasePage).toHaveBeenCalledWith([mixed[1]], ['group-one'], expect.any(String));
  expect(select.props('modelValue')).toEqual(['one']);
});

it('整单一并带入部分办过的旧需求和新增产品，并点名无法带入的款', async () => {
  const baseOptions = await api.fetchPackagingPurchaseOptions();
  vi.mocked(api.fetchPackagingPurchaseOptions).mockResolvedValue({
    ...baseOptions,
    partially_filled_purchase_groups: [{ id: 'group-one', production_task_id: 'one', task_number: 'HT-one' }]
  });
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({
    data: [sources[1]],
    unavailable_products: [
      { production_task_id: 'one', product_name: '蓝椅', product_line_number: 3, reason: '该产品最新 BOM 尚未校验。' }
    ]
  });
  const { page } = await open();
  await choose(page, ['one']);
  expect(api.preparePackagingPurchasePage).toHaveBeenCalledWith([sources[1]], ['group-one'], expect.any(String));
  expect(page.text()).toContain('第 3 款 蓝椅');
  expect(page.text()).toContain('尚未校验');
});

it('从任务通知可以打开原包材需求', async () => {
  const existing = sources.map(source => ({
    ...source,
    existing_purchase_group_id: `group-${source.production_task_id}`
  }));
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({ data: existing, unavailable_products: [] });
  const { page } = await open('/packaging-purchases/new?production_task_id=one');
  expect(api.fetchPackagingPurchasePage).toHaveBeenCalledWith(['group-one'], expect.any(String));
  expect(taskSelect(page).props('modelValue')).toEqual(['one']);
  expect(materialTable(page).text()).toContain('纸箱-one');
});

it('重新打开选择时，零批次包材需求可按任务号直接读取原单', async () => {
  const original = group('one');
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({ data: [], unavailable_products: [] });
  vi.mocked(api.fetchPackagingPurchaseOptions).mockImplementationOnce(async () => ({
    production_tasks: [],
    suppliers: [],
    currencies: [],
    default_currency_id: null,
    unstarted_purchase_groups: [{ id: original.id, production_task_id: 'one', task_number: 'HT-one' }]
  }));
  const { page, router } = await open();
  expect(
    taskSelect(page)
      .findAllComponents(ElOption)
      .map(option => option.props('value'))
  ).toEqual(['one']);
  await choose(page, ['one']);
  expect(router.currentRoute.value.name).toBe('packaging-purchase-batch');
  expect(api.fetchPackagingPurchasePage).toHaveBeenCalledExactlyOnceWith([original.id], expect.any(String));
  expect(api.preparePackagingPurchasePage).not.toHaveBeenCalled();
  expect(materialTable(page).text()).toContain('纸箱-one');
});

it('同页准备失败仍可选，已建零批次取消勾选后可重新选择原需求', async () => {
  const third = { ...sources[2], production_task_id: 'three', task_number: 'HT-three', bom_id: 'bom-d' };
  vi.mocked(api.fetchPackagingPurchaseSourcePage).mockResolvedValue({
    data: [...sources, third],
    unavailable_products: []
  });
  vi.mocked(api.preparePackagingPurchasePage).mockRejectedValueOnce(new Error('prepare failed'));
  const { page } = await open();
  const options = () =>
    taskSelect(page)
      .findAllComponents({ name: 'ElOption' })
      .map(option => option.props('value'));
  await choose(page, ['one']);
  expect(options()).toContain('one');
  await choose(page, ['one', 'two']);
  expect(taskSelect(page).props('modelValue')).toEqual(['one', 'two']);
  await choose(page, ['two']);
  expect(options().sort()).toEqual(['one', 'three', 'two']);
  expect(api.fetchPackagingPurchasePage).toHaveBeenLastCalledWith(['group-two'], expect.any(String));
  expect(materialTable(page).text()).toContain('纸箱-two');
  await choose(page, ['one', 'two']);
  expect(api.fetchPackagingPurchasePage).toHaveBeenLastCalledWith(
    expect.arrayContaining(['group-one', 'group-two']),
    expect.any(String)
  );
  expect(api.preparePackagingPurchasePage).toHaveBeenCalledTimes(2);
  await choose(page, ['two']);
  await choose(page, ['two', 'three']);
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith([third], ['group-two'], expect.any(String));
});

it('多选任务后仍然只有一张可填表，同任务两份 BOM 一起加载', async () => {
  const { page, router } = await open();
  const originalTab = createPageTab({ ...router.currentRoute.value, meta: { layout: 'erp' } });
  expect(page.get('h1').text()).toBe('填写包材采购');
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1);
  expect(page.text()).toContain('选择生产任务单后即可填写包材');
  expect(api.preparePackagingPurchasePage).not.toHaveBeenCalled();

  let resolveFirstPage!: (page: { groups: PurchaseGroup[]; etag: string }) => void;
  vi.mocked(api.preparePackagingPurchasePage).mockReturnValueOnce(
    new Promise(resolve => {
      resolveFirstPage = resolve;
    })
  );
  await choose(page, ['one']);
  expect(taskSelect(page).props('modelValue')).toEqual(['one']);
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith(sources.slice(0, 2), [], expect.any(String));
  resolveFirstPage({ groups: [group('one')], etag: '"first-etag"' });
  await flushPromises();
  expect(router.currentRoute.value.name).toBe('packaging-purchase-batch');
  expect(createPageTab({ ...router.currentRoute.value, meta: { layout: 'erp' } })?.id).toBe(originalTab?.id);
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1);
  const firstSession = router.currentRoute.value.query.batch_session_id;
  const taskRow = (task: string) =>
    materialTable(page)
      .findAll('tbody tr')
      .find(row => row.text().includes(`HT-${task}`))!;
  const firstQty = () => taskRow('one').get<HTMLInputElement>('input[aria-label="实际采购数量"]');
  expect(page.get('[data-testid="packaging-material-table"] thead th').text()).toBe('生产任务单号');
  expect(firstQty().element.disabled).toBe(false);
  await firstQty().setValue('12');

  await choose(page, ['one', 'two']);
  expect(api.preparePackagingPurchasePage).toHaveBeenLastCalledWith(sources.slice(2), ['group-one'], firstSession);
  expect(api.fetchPackagingPurchasePage).not.toHaveBeenCalled();
  expect(api.preparePackagingPurchase).not.toHaveBeenCalled();
  expect(page.findAll('[data-testid="packaging-material-table"]')).toHaveLength(1);
  expect(taskRow('two').text()).toContain('纸箱-two');
  const headings = materialTable(page)
    .findAll('thead th')
    .map(cell => cell.text());
  expect(headings).not.toContain('BOM');
  expect(taskRow('two').text()).not.toContain('BOM-two');
  expect(headings.filter(label => label === '颜色')).toHaveLength(1);
  expect(headings).not.toContain('材质');
  const actionColumn = headings.indexOf('需求操作');
  expect(actionColumn).toBeGreaterThan(-1);
  const actionCell = taskRow('two').findAll('td')[actionColumn];
  expect(actionCell.classes()).not.toContain('el-table-fixed-column--right');
  expect(actionCell.text()).toBe('选择');
  expect(actionCell.get('button').attributes('aria-label')).toContain('纸箱-two');
  const cells = taskRow('two')
    .findAll('td')
    .map(cell => cell.text());
  for (const [field, value] of [
    ['规格', '20×30'],
    ['颜色', '白色'],
    ['需求量', '20 个']
  ] as const) {
    expect(cells[headings.indexOf(field)]).toBe(value);
  }
  expect(taskRow('two').get('.material-name').text()).toBe('纸箱-two + 瓦楞纸');
  expect(cells[headings.indexOf('物料信息')]).toContain('印刷版本：客户版 A');
  expect(page.find('[aria-label="单价计价方式"]').exists()).toBe(false);
  expect(taskRow('two').get<HTMLInputElement>('input[aria-label="采购单价"]').element.disabled).toBe(false);
  expect(firstQty().element.value).toBe('12');
  expect(router.currentRoute.value.query.batch_session_id).toBe(firstSession);
  expect(router.currentRoute.value.query.group_ids).toEqual(['group-one', 'group-two']);
  expect(page.text()).not.toContain('分类');
});

it.each([
  { scenario: '全部换规格', original: '0', replacement: '20', expected: ['A', 'B1', 'C', 'D'] },
  { scenario: '保留两种规格', original: '10', replacement: '10', expected: ['A', 'B', 'B1', 'C', 'D'] },
  { scenario: '再次调整拆出的规格', original: '10', replacement: '0', expected: ['A', 'B', 'B2', 'C', 'D'] }
])('重新打开采购页后，$scenario 的包材仍在原位置，独立新增行在末尾', async ({ original, replacement, expected }) => {
  const g = group('one');
  const template = g.progress.lines[0];
  const line = (id: string, line_number: number, remaining = '20', parent?: string): PurchaseGroupProgressLine => ({
    ...template,
    id,
    line_number,
    remaining_purchase_quantity: remaining,
    source_snapshot: { ...template.source_snapshot, part_name_snapshot: id, packaging_replaces_line_id: parent }
  });
  // API 按写入顺序返回行，D 是单独新增的包材。
  g.progress.lines = [
    line('A', 1),
    line('B', 2, original),
    line('C', 3),
    line('D', 4),
    line('B1', 5, replacement, 'B')
  ];
  if (replacement === '0') g.progress.lines.push(line('B2', 6, '10', 'B1'));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-etag"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  const table = materialTable(page);
  expect(table.findAll('tbody .material-name').map(name => name.text())).toEqual(
    expected.map(name => `${name} + 瓦楞纸`)
  );
});

it('统一交期填到所有可编辑明细，单行仍可调整', async () => {
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const bulk = page.get<HTMLInputElement>('input[aria-label="统一交期"]');
  const dates = page.findAll<HTMLInputElement>('input[aria-label="采购交期"]');

  await bulk.setValue('2026-12-16');
  await flushPromises();
  expect(dates.map(date => date.element.value)).toEqual(['2026-12-16', '2026-12-16']);

  await dates[0].setValue('2026-12-17');
  await flushPromises();
  expect(dates.map(date => date.element.value)).toEqual(['2026-12-17', '2026-12-16']);
  expect(bulk.element.value).toBe('');
});

it('续填时保留本批草稿和对应任务，满量行收起后仍可统一确认', async () => {
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one', true)], etag: '"saved-etag"' });
  const { page } = await open(`/packaging-purchases/batch?batch_session_id=${session}`);
  expect(api.fetchPackagingPurchasePage).toHaveBeenCalledWith([], session);
  expect(materialTable(page).text()).toContain('暂无待采购包材');
  expect(page.text()).toContain('已保存 1 张供应商草稿');
  expect(selectNamed(page, '下单记录类型').props('modelValue')).toBe('SUPPLEMENT');
  const confirm = page.findAll('button').find(node => node.text() === '统一确认采购')!;
  expect(confirm.element.disabled).toBe(false);
  await choose(page, []);
  expect(taskSelect(page).props('modelValue')).toEqual(['one']);
  expect(api.preparePackagingPurchase).not.toHaveBeenCalled();
});

it.each([true, false])('统一确认已有草稿，直接发布为 %s 时使用对应的合同流程', async publish => {
  const draft = group('one', true);
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [draft], etag: '"草稿"' });
  const { page, router } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await button(page, '统一确认采购').trigger('click');
  const choice = page.get<HTMLInputElement>('input[type="checkbox"]');
  expect(choice.element.checked).toBe(true);
  if (!publish) await choice.setValue(false);
  const completed = group('one', true);
  completed.batches[0].status = publish ? 'PURCHASING' : 'SUBMITTED';
  vi.mocked(api.writePackagingPurchasePage).mockResolvedValue({ groups: [completed], etag: '"已确认"' });
  await button(page, publish ? '确认并发布' : '确认采购').trigger('click');
  await flushPromises();
  expect(api.writePackagingPurchasePage).toHaveBeenCalledWith(
    'confirm',
    ['group-one'],
    session,
    '"草稿"',
    undefined,
    expect.any(Map),
    publish
  );
  expect(router.currentRoute.value.name).toBe(publish ? 'packaging-purchase-batch' : 'supplier-purchase-sheets');
  if (publish) expect(page.text()).toContain('查看本批供应商采购表');
});

const carton = {
  id: 'catalog',
  name: '纸箱',
  category_key: 'PACKAGING',
  template_key: 'CARTON',
  updated_at: 'v1',
  spray_enabled: false
};
function prepareCatalogOptions() {
  vi.mocked(api.fetchPackagingMaterials).mockResolvedValue([carton]);
  vi.mocked(api.fetchPackagingMaterialOptions).mockResolvedValue({
    categories: [
      {
        key: 'PACKAGING',
        label: '包材',
        templates: [
          {
            key: 'CARTON',
            label: '纸箱',
            supports_spray: false,
            fields: [{ key: 'size', label: '长宽高尺寸', kind: 'text' }]
          }
        ]
      }
    ],
    spray_fields: [],
    units: [],
    warehouses: []
  });
  vi.mocked(api.fetchPackagingMaterial).mockResolvedValue({
    etag: '"catalog-v1"',
    data: {
      ...carton,
      base_warehouse_id: null,
      semi_warehouse_id: null,
      values: [{ id: 'size-id', scope: 'BASE', field_key: 'size', value: '40×25×30', parent_id: null }],
      units: [{ id: 'allowed-unit', unit_id: 'unit-id', unit_name: '个', scope: 'BASE' }]
    }
  });
}

function button(page: VueWrapper, label: string) {
  return page.findAll('button').find(node => node.text() === label)!;
}
async function rowMenu(page: VueWrapper, task = 'one') {
  const trigger = page.get(`button[aria-label="HT-${task} 纸箱-${task} 选择操作"]`);
  await trigger.trigger('click');
  const menuSelector = `[role="menu"][aria-labelledby="${trigger.attributes('id')}"]`;
  await vi.waitFor(() => expect(document.querySelector(menuSelector)).not.toBeNull());
  return Array.from(document.querySelectorAll<HTMLElement>(`${menuSelector} [role="menuitem"]`));
}

async function chooseAction(page: VueWrapper, label: string) {
  const items = await rowMenu(page);
  const item = items.find(node => node.textContent?.trim() === label);
  expect(item).toBeDefined();
  item!.click();
  await flushPromises();
}

async function chooseActualCarton(page: VueWrapper) {
  page
    .findAllComponents(ElSelect)
    .find(s => s.attributes('aria-label') === '实际包材' || s.find('input[aria-label="实际包材"]').exists())!
    .vm.$emit('change', 'catalog');
  await flushPromises();
  const size = page
    .findAllComponents(ElSelect)
    .find(s => s.attributes('aria-label') === '长宽高尺寸' || s.find('input[aria-label="长宽高尺寸"]').exists())!;
  expect(size.props('allowCreate')).toBe(true);
  size.vm.$emit('change', '40×25×30');
  await flushPromises();
}

it('多单新增成功后留在弹窗填下一单，失败保留输入，最后一单保存后回到完整明细', async () => {
  prepareCatalogOptions();
  const groups = [group('one'), group('two')];
  const empty = groups.map(g => ({ ...g, progress: { ...g.progress, lines: [] } }));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: empty, etag: '"v1"' });
  vi.mocked(api.writePackagingRequirement)
    .mockRejectedValueOnce(new Error('保存失败'))
    .mockResolvedValueOnce({ groups: [groups[0], empty[1]], etag: '"v2"' })
    .mockResolvedValueOnce({ groups, etag: '"v3"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const task = () => page.get('.requirement-form label').getComponent(ElSelect);
  const quantity = () => page.get<HTMLInputElement>('input[aria-label="包材需求量"]');
  await button(page, '新增包材').trigger('click');
  await flushPromises();
  expect(task().props('modelValue')).toBe('one');
  await chooseActualCarton(page);
  await quantity().setValue('4');
  await button(page, '保存并新增下一个').trigger('click');
  await flushPromises();
  expect(task().props('modelValue')).toBe('one');
  expect(quantity().element.value).toBe('4');
  await button(page, '保存并新增下一个').trigger('click');
  await flushPromises();
  expect(task().props('modelValue')).toBe('two');
  expect(
    task()
      .findAllComponents(ElOption)
      .map(o => o.props('value'))
  ).toEqual(['two']);
  expect(quantity().element.value).toBe('');
  expect(button(page, '保存需求').element.disabled).toBe(true);
  expect(materialTable(page).text()).toContain('纸箱-one');
  await chooseActualCarton(page);
  await quantity().setValue('7');
  await button(page, '保存需求').trigger('click');
  await flushPromises();
  expect(api.writePackagingRequirement).toHaveBeenLastCalledWith(
    ['group-one', 'group-two'],
    session,
    '"v2"',
    expect.objectContaining({ group_id: 'group-two', required_quantity: '7' })
  );
  expect(page.find('.requirement-form').exists()).toBe(false);
  const table = materialTable(page);
  expect(table.text()).toContain('纸箱-one');
  expect(table.text()).toContain('纸箱-two');
});

it('无 BOM 包材时按对应产品的订单数量新增目录包材', async () => {
  prepareCatalogOptions();
  const empty = group('one');
  empty.progress.lines = [];
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [empty], etag: '"page-v1"' });
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [group('one')], etag: '"page-v2"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await button(page, '新增包材').trigger('click');
  await flushPromises();
  await chooseActualCarton(page);
  await page.get('input[aria-label="每份包材装成品数"]').setValue('8');
  expect(page.get<HTMLInputElement>('input[aria-label="包材需求量"]').element.value).toBe('125');
  await button(page, '保存需求').trigger('click');
  await flushPromises();
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(['group-one'], session, '"page-v1"', {
    operation: 'add',
    group_id: 'group-one',
    material_catalog_id: 'catalog',
    catalog_version: 'v1',
    attributes: { size: '40×25×30' },
    unit_id: 'unit-id',
    units_per_box: '8'
  });
  expect(page.text()).toContain('纸箱-one');
});

it('已购20箱、原规格保留10箱时只对剩余700件计算新规格需求', async () => {
  prepareCatalogOptions();
  const g = group('one');
  const old = g.progress.lines[0];
  Object.assign(old, {
    required_quantity: '100',
    planned_purchase_quantity: '20',
    purchased_quantity: '20',
    remaining_purchase_quantity: '80'
  });
  Object.assign(old.source_snapshot, { source_quantity_field: 'units_per_box', source_quantity_text: '10' });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-v1"' });
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [g], etag: '"page-v2"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await chooseAction(page, '调整包材');
  await chooseActualCarton(page);
  await page.get('input[aria-label="原规格继续采购量"]').setValue('10');
  await page.get('input[aria-label="每份包材装成品数"]').setValue('8');
  expect(page.get<HTMLInputElement>('input[aria-label="包材需求量"]').element.value).toBe('88');
  await page.get('input[aria-label="包材需求量"]').setValue('90');
  await button(page, '保存需求').trigger('click');
  await flushPromises();
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(
    ['group-one'],
    session,
    '"page-v1"',
    expect.objectContaining({
      operation: 'adjust',
      line_id: 'line-one',
      keep_quantity: '10',
      units_per_box: '8',
      required_quantity: '90'
    })
  );
  await chooseAction(page, '无需采购');
  await button(page, '确认无需采购').trigger('click');
  expect(api.writePackagingRequirement).toHaveBeenLastCalledWith(['group-one'], session, '"page-v2"', {
    operation: 'skip',
    group_id: 'group-one',
    line_id: 'line-one'
  });
});

it('原品名的 BOM 尺寸可以直接保存，只在本行的原品名下列为选项', async () => {
  prepareCatalogOptions();
  const g = group('one');
  g.progress.lines[0].source_snapshot.material_selection_snapshot = {
    schema_version: 1,
    catalog_id: 'catalog',
    catalog_version: 'old',
    name: '纸箱',
    category_key: 'PACKAGING',
    template_key: 'CARTON',
    scope: 'BASE',
    processing_state: 'RAW',
    processing_stage: 'RAW',
    attributes: { size: '108*79' },
    unit_id: 'unit-id',
    unit_name: '个',
    display_name: '纸箱 / 108*79 / 个'
  };
  const detail = await api.fetchPackagingMaterial('catalog');
  vi.mocked(api.fetchPackagingMaterials).mockResolvedValue([carton, { ...carton, id: 'other', name: '其他纸箱' }]);
  vi.mocked(api.fetchPackagingMaterial).mockImplementation(async id => ({ ...detail, data: { ...detail.data, id } }));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-v1"' });
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [g], etag: '"page-v2"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  const select = (label: string) =>
    page.findAllComponents(ElSelect).find(s => s.find(`input[aria-label="${label}"]`).exists())!;
  const sizes = () =>
    select('长宽高尺寸')
      .findAllComponents(ElOption)
      .map(option => option.props('value'));
  await chooseAction(page, '调整包材');
  expect(sizes()).toContain('108*79');
  expect(select('长宽高尺寸').props('modelValue')).toBe('108*79');
  await button(page, '保存需求').trigger('click');
  await flushPromises();
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(
    ['group-one'],
    session,
    '"page-v1"',
    expect.objectContaining({
      line_id: 'line-one',
      material_catalog_id: 'catalog',
      attributes: { size: '108*79' }
    })
  );
  expect(api.addPackagingMaterialOption).not.toHaveBeenCalled();
  await chooseAction(page, '调整包材');
  select('实际包材').vm.$emit('change', 'other');
  await flushPromises();
  expect(sizes()).toEqual(['40×25×30']);
});

it('跟单输入尺寸和采购单位后自动选中，使用最新版本保存', async () => {
  prepareCatalogOptions();
  const initial = await api.fetchPackagingMaterial('catalog');
  vi.mocked(api.addPackagingMaterialOption).mockResolvedValue({
    etag: '"catalog-v2"',
    data: {
      ...initial.data,
      updated_at: 'v2',
      values: [
        ...initial.data.values,
        { id: 'new-size', scope: 'BASE', field_key: 'size', value: '90×40×30', parent_id: null }
      ]
    }
  });
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups: [group('one')], etag: '"page-v2"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await button(page, '新增包材').trigger('click');
  await flushPromises();
  const select = (label: string) =>
    page.findAllComponents(ElSelect).find(s => s.find(`input[aria-label="${label}"]`).exists())!;
  select('实际包材').vm.$emit('change', 'catalog');
  await flushPromises();
  expect(select('长宽高尺寸').props('allowCreate')).toBe(true);
  select('长宽高尺寸').vm.$emit('change', '90×40×30');
  await flushPromises();
  expect(api.addPackagingMaterialOption).toHaveBeenCalledWith('catalog', 'size', '90×40×30', '"catalog-v1"');
  vi.mocked(api.addPackagingMaterialOption).mockResolvedValue({
    etag: '"catalog-v3"',
    data: {
      ...initial.data,
      updated_at: 'v3',
      units: [...initial.data.units, { id: 'option-new', unit_id: 'new-unit', unit_name: '摞', scope: 'BASE' }]
    }
  });
  select('采购单位').vm.$emit('change', '摞');
  await flushPromises();
  expect(api.addPackagingMaterialOption).toHaveBeenLastCalledWith('catalog', 'unit', '摞', '"catalog-v2"');
  expect(select('采购单位').props('modelValue')).toBe('new-unit');
  await page.get('input[aria-label="包材需求量"]').setValue('15');
  await button(page, '保存需求').trigger('click');
  expect(api.writePackagingRequirement).toHaveBeenCalledWith(
    ['group-one'],
    session,
    '"page-etag"',
    expect.objectContaining({
      catalog_version: 'v3',
      unit_id: 'new-unit',
      attributes: { size: '90×40×30' },
      required_quantity: '15'
    })
  );
});

it('同任务两款各需一个相同的箱时，一行显示两个产品和合计采购数', async () => {
  const g = group('one');
  const line = g.progress.lines[0];
  Object.assign(line, { required_quantity: '2', remaining_purchase_quantity: '2' });
  line.source_snapshot.product_name_snapshot = '蓝椅';
  line.source_snapshot.source_contributions = ['蓝椅', '绿椅'].map((name, i) => ({
    bom_id: `bom-${i}`,
    bom_line_id: `line-${i}`,
    product_line_id: `product-${i}`,
    product_name: name,
    product_color: '',
    required_quantity: '1',
    source_unit_text: '个'
  }));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-etag"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  const rows = materialTable(page).findAll('tbody tr');
  expect(rows).toHaveLength(1);
  expect(rows[0].text()).toContain('蓝椅、绿椅');
  expect(rows[0].get<HTMLInputElement>('input[aria-label="实际采购数量"]').element.value).toBe('2');
});

it('历史多款合并行仍可按整单调整或跳过', async () => {
  const g = group('one');
  g.progress.lines[0].can_separate_packaging = true;
  g.progress.lines[0].source_snapshot.source_contributions = ['a', 'b'].map(id => ({
    bom_id: `bom-${id}`,
    bom_line_id: `bom-line-${id}`,
    product_line_id: id,
    product_name: id,
    product_color: '',
    required_quantity: '10',
    source_unit_text: '个'
  }));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-etag"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  const menu = await rowMenu(page);
  expect(menu.map(item => item.textContent?.trim())).toEqual(['调整包材', '无需采购']);
  menu[1].click();
  await flushPromises();
  const props = page.getComponent({ name: 'PackagingRequirementDialog' }).props() as {
    line: PurchaseGroupProgressLine;
  };
  expect(props.line.id).toBe('line-one');
  expect(api.writePackagingRequirement).not.toHaveBeenCalled();
});

it('相同实物在同一行填写，确认时各任务取自己的剩余数量', async () => {
  const groups = [group('one'), group('two')];
  for (const g of groups)
    Object.assign(g.progress.lines[0], {
      packaging_material_key: 'carton-30',
      required_quantity: '1',
      remaining_purchase_quantity: '1'
    });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups, etag: '"page-etag"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const batchType = selectNamed(page, '下单记录类型');
  expect(batchType.props('modelValue')).toBe('NORMAL');
  expect(batchType.findAllComponents(ElOption).map(option => option.props('label'))).toEqual(['正常采购', '补料']);
  batchType.vm.$emit('update:modelValue', 'SUPPLEMENT');
  const rows = materialTable(page).findAll('tbody tr');
  expect(rows).toHaveLength(1);
  expect(rows[0].text()).toContain('HT-one');
  expect(rows[0].text()).toContain('HT-two');
  expect(rows[0].get<HTMLInputElement>('input[aria-label="实际采购数量"]').element.value).toBe('2');
  expect(rows[0].findAll('input[aria-label="采购单价"]')).toHaveLength(1);
  const row = rows[0];
  row.getComponent(ElSelect).vm.$emit('update:modelValue', 'box-vendor');
  await row.get('input[aria-label="采购交期"]').setValue('2026-12-19');
  await row.get('input[aria-label="采购单价"]').setValue('2.5');
  const artwork = new File(['mark'], '箱唛.pdf', { type: 'application/pdf' });
  const otherArtwork = new File(['other mark'], '另一任务.pdf', { type: 'application/pdf' });
  const uploads = row.findAllComponents({ name: 'PackagingPrintFiles' });
  expect(uploads).toHaveLength(2);
  uploads[0].vm.$emit('change', [artwork]);
  uploads[1].vm.$emit('change', [otherArtwork]);
  await button(page, '统一确认采购').trigger('click');
  const review = page.get('[data-testid="review-lines"]');
  expect(review.findAll('tbody tr').map(tr => tr.findAll('td')[0].text())).toEqual(['HT-one', 'HT-two']);
  let sentFiles: [string, File[]][] = [];
  vi.mocked(api.writePackagingPurchasePage).mockImplementation(
    async (_action, _ids, _session, _etag, _batch, files) => {
      sentFiles = [...(files?.entries() || [])];
      return { groups, etag: '"v2"' };
    }
  );
  await button(page, '确认并发布').trigger('click');
  expect(sentFiles).toEqual([
    ['line-one', [artwork]],
    ['line-two', [otherArtwork]]
  ]);
  expect(api.writePackagingPurchasePage).toHaveBeenCalledWith(
    'confirm',
    ['group-one', 'group-two'],
    session,
    '"page-etag"',
    expect.objectContaining({
      batch_type: 'SUPPLEMENT',
      lines: ['one', 'two'].map(id => ({
        purchase_group_line_id: `line-${id}`,
        supplier_id: 'box-vendor',
        delivery_date: '2026-12-19',
        actual_purchase_quantity: '1',
        unit_price: '2.5'
      }))
    }),
    expect.any(Map),
    true
  );
});

it('单个任务历史多行按来源余量依次分配四位小数，跨任务分批只改指定任务', async () => {
  const groups = [group('one'), group('two')];
  const first = groups[0].progress.lines[0];
  first.remaining_purchase_quantity = '0.1001';
  groups[0].progress.lines.push({ ...first, id: 'line-one-2', remaining_purchase_quantity: '0.2002' });
  for (const g of groups)
    for (const line of g.progress.lines) Object.assign(line, { packaging_material_key: 'shared' });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups, etag: '"v1"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const row = page.get('[data-testid="packaging-material-table"] tbody tr');
  await button(page, '按任务分批').trigger('click');
  const input = document.querySelector<HTMLInputElement>('input[aria-label="HT-one 本批采购数量"]')!;
  input.value = '0.2002';
  input.dispatchEvent(new Event('input', { bubbles: true }));
  await flushPromises();
  expect(row.get<HTMLInputElement>('input[aria-label="实际采购数量"]').element.value).toBe('20.2002');
  row.getComponent(ElSelect).vm.$emit('update:modelValue', 'box-vendor');
  await row.get('input[aria-label="采购交期"]').setValue('2026-12-19');
  await row.get('input[aria-label="采购单价"]').setValue('1.5');
  await button(page, '统一确认采购').trigger('click');
  vi.mocked(api.writePackagingPurchasePage).mockResolvedValue({ groups, etag: '"v2"' });
  await button(page, '确认并发布').trigger('click');
  const lines = vi.mocked(api.writePackagingPurchasePage).mock.calls[0][4]!.lines;
  expect(lines.map(line => [line.purchase_group_line_id, line.actual_purchase_quantity])).toEqual([
    ['line-one', '0.1001'],
    ['line-one-2', '0.1001'],
    ['line-two', '20']
  ]);
});

it('合并显示保留已经分别填写的价格，选择操作只交付所选任务的全部来源行', async () => {
  const groups = [group('one'), group('two')];
  const old = groups[0].progress.lines[0];
  groups[0].progress.lines.push({ ...old, id: 'historic', line_number: 2 });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups, etag: '"v1"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const table = materialTable(page);
  const prices = table.findAll('input[aria-label="采购单价"]');
  for (const [index, price] of prices.entries()) await price.setValue(String(index + 1));
  const merged = groups.map(entry => ({
    ...entry,
    progress: {
      ...entry.progress,
      lines: entry.progress.lines.map(line => ({ ...line, packaging_material_key: 'same' }))
    }
  }));
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: merged, etag: '"v2"' });
  await button(page, '刷新').trigger('click');
  await flushPromises();
  expect(table.findAll('tbody tr')).toHaveLength(1);
  expect(table.get('input[aria-label="采购单价"]').attributes('placeholder')).toBe('已分别填写');
  const trigger = table.get('button[aria-label*="选择操作"]');
  await trigger.trigger('click');
  const menu = `[role="menu"][aria-labelledby="${trigger.attributes('id')}"]`;
  await vi.waitFor(() => expect(document.querySelector(menu)).not.toBeNull());
  const adjust = Array.from(document.querySelectorAll<HTMLElement>(`${menu} [role="menuitem"]`)).find(
    item => item.textContent?.trim() === 'HT-one · 调整包材'
  )!;
  adjust.click();
  await flushPromises();
  const dialog = page.getComponent({ name: 'PackagingRequirementDialog' });
  const props = dialog.props() as { line: PurchaseGroupProgressLine; lines: PurchaseGroupProgressLine[] };
  expect(props.line.remaining_purchase_quantity).toBe('40');
  expect(props.lines.map(line => line.id)).toEqual(['line-one', 'historic']);
  dialog.vm.$emit('close');
  await flushPromises();
  const row = table.get('tbody tr');
  row.getComponent(ElSelect).vm.$emit('update:modelValue', 'box-vendor');
  await row.get('input[aria-label="采购交期"]').setValue('2026-12-19');
  await button(page, '统一确认采购').trigger('click');
  vi.mocked(api.writePackagingPurchasePage).mockResolvedValue({ groups: merged, etag: '"v3"' });
  await button(page, '确认并发布').trigger('click');
  const lines = vi.mocked(api.writePackagingPurchasePage).mock.calls[0][4]!.lines;
  expect(lines.map(line => line.unit_price)).toEqual(['1', '2', '3']);
});

it('整单新增不再选择产品，六件和四件按各款每箱十件算出两个箱', async () => {
  prepareCatalogOptions();
  const g = group('one');
  const first = { ...g.products![0], order_quantity: '6' };
  g.products = [first, { ...first, product_line_id: 'second', order_quantity: '4' }];
  g.progress.lines = [];
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [g], etag: '"page-v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await button(page, '新增包材').trigger('click');
  await flushPromises();
  expect(page.find('input[aria-label="包材所属产品"]').exists()).toBe(false);
  await chooseActualCarton(page);
  await page.get('input[aria-label="每份包材装成品数"]').setValue('10');
  expect(page.get<HTMLInputElement>('input[aria-label="包材需求量"]').element.value).toBe('2');
});

it('提交结果不明时只能原样重试，不能返回修改，重试使用同一请求号', async () => {
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one')], etag: '"v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  selectNamed(page, '供应商').vm.$emit('update:modelValue', 'box-vendor');
  await page.get('input[aria-label="采购交期"]').setValue('2026-12-19');
  await page.get('input[aria-label="采购单价"]').setValue('2.5');
  expect(page.get('[data-testid="packaging-total"]').text()).toBe('¥ 50.00');
  await button(page, '统一确认采购').trigger('click');
  vi.mocked(api.writePackagingPurchasePage)
    .mockRejectedValueOnce({ isAxiosError: true, response: { status: 502 } })
    .mockRejectedValueOnce({ isAxiosError: true, response: { status: 412, data: { detail: '采购单已变化。' } } });
  await button(page, '确认并发布').trigger('click');
  await flushPromises();
  expect(page.text()).toContain('提交结果尚未确认。请重试本次提交。');
  expect(button(page, '返回修改').element.disabled).toBe(true);
  await button(page, '确认并发布').trigger('click');
  await flushPromises();
  const [first, second] = vi.mocked(api.writePackagingPurchasePage).mock.calls;
  expect(second[4]!.request_id).toBe(first[4]!.request_id);
  expect(second).toEqual(first);
  expect(button(page, '返回修改').element.disabled).toBe(false);
  expect(page.text()).toContain('采购单已变化。请关闭核对窗口后刷新。');
});

it('按供应商保存草稿前必须填好供应商和交期', async () => {
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one')], etag: '"v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await page.get('input[aria-label="采购单价"]').setValue('2.5');
  await button(page, '统一确认采购').trigger('click');
  expect(page.text()).toContain('任务 HT-one 第 1 行需要填写供应商和采购交期。');
  expect(page.find('[data-testid="review-lines"]').exists()).toBe(false);
});

it('按整单计价：填一个总价，按各任务单数量分到分，数量照样提交', async () => {
  const groups = [group('one'), group('two')];
  Object.assign(groups[0].progress.lines[0], { packaging_material_key: 'manual', remaining_purchase_quantity: '1000' });
  Object.assign(groups[1].progress.lines[0], { packaging_material_key: 'manual', remaining_purchase_quantity: '2000' });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups, etag: '"v1"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  const row = materialTable(page).get('tbody tr');
  selectNamed(page, '计价方式').vm.$emit('update:modelValue', 'whole');
  await flushPromises();
  expect(row.find('input[aria-label="采购单价"]').exists()).toBe(false);
  row.getComponent(ElSelect).vm.$emit('update:modelValue', 'box-vendor');
  await row.get('input[aria-label="采购交期"]').setValue('2026-12-19');
  await row.get('input[aria-label="整单价"]').setValue('100');
  expect(row.get('.line-amount').text()).toBe('100.00');
  await button(page, '统一确认采购').trigger('click');
  expect(page.get('[data-testid="review-lines"]').text()).toContain('整单 33.33');
  vi.mocked(api.writePackagingPurchasePage).mockResolvedValue({ groups, etag: '"v2"' });
  await button(page, '确认并发布').trigger('click');
  const { lines } = vi.mocked(api.writePackagingPurchasePage).mock.calls[0][4]!;
  expect(lines.map(line => [line.actual_purchase_quantity, line.unit_price, line.set_pricing])).toEqual([
    ['1000', null, { anchor_id: 'line-one', quantity: 1, unit_price: '33.33', whole_order: true }],
    ['2000', null, { anchor_id: 'line-two', quantity: 1, unit_price: '66.67', whole_order: true }]
  ]);
});

it('整单价填错时说明原因，不能提交；换回按数量还能照常填单价', async () => {
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one')], etag: '"v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  const row = materialTable(page).get('tbody tr');
  await row.get('input[aria-label="采购单价"]').setValue('2');
  selectNamed(page, '计价方式').vm.$emit('update:modelValue', 'whole');
  await flushPromises();
  await row.get('input[aria-label="整单价"]').setValue('180.005');
  expect(page.text()).toContain('整单价要大于 0，最多两位小数');
  expect(button(page, '统一确认采购').attributes('disabled')).toBeDefined();
  await row.get('input[aria-label="整单价"]').setValue('180');
  expect(row.get('.line-amount').text()).toBe('180.00');
  selectNamed(page, '计价方式').vm.$emit('update:modelValue', 'unit');
  await flushPromises();
  expect(row.get<HTMLInputElement>('input[aria-label="采购单价"]').element.value).toBe('2');
  expect(row.get('.line-amount').text()).toBe('40.00');
});

const kinds = [
  { name: '说明书', keywords: ['说明书'], excluded: [] },
  { name: '水洗标', keywords: ['水洗标'], excluded: ['外袋'] }
];
/** 只找表体里的按钮，表格还有一份量列宽用的 */
const kindButton = (page: VueWrapper, label: string) =>
  page.findAll('tbody button').find(node => node.text() === label)!;
const kindTask = (missing: string[], skipped: { name: string; by: string }[] = []) => ({
  production_task_id: 'one',
  task_number: 'HT-one',
  missing,
  skipped
});

it('BOM 里没录的常用包材列出来：不要的记下是谁点的，能改回来，不拦采购', async () => {
  vi.mocked(kindApi.fetchPackagingKinds).mockResolvedValue({ kinds, tasks: [kindTask(['说明书', '水洗标'])] });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one')], etag: '"v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  expect(kindApi.fetchPackagingKinds).toHaveBeenLastCalledWith(['one']);
  expect(page.text()).toContain('BOM 里没录的包材');
  vi.mocked(kindApi.skipPackagingKind).mockResolvedValueOnce({
    kinds,
    tasks: [kindTask(['水洗标'], [{ name: '说明书', by: '示例跟单' }])]
  });
  await kindButton(page, '这单不要').trigger('click');
  await flushPromises();
  expect(kindApi.skipPackagingKind).toHaveBeenCalledWith('one', '说明书', true);
  expect(page.text()).toContain('不要（示例跟单）');
  vi.mocked(kindApi.skipPackagingKind).mockResolvedValueOnce({ kinds, tasks: [kindTask(['说明书', '水洗标'])] });
  await kindButton(page, '改回来').trigger('click');
  await flushPromises();
  expect(kindApi.skipPackagingKind).toHaveBeenLastCalledWith('one', '说明书', false);
  expect(page.text()).not.toContain('示例跟单');
});

it('点“加进来”只给这张单加这一类：品名只有一个就选好，存完就关，清单跟着更新', async () => {
  prepareCatalogOptions();
  const [first] = await api.fetchPackagingMaterials();
  vi.mocked(api.fetchPackagingMaterials).mockResolvedValue([
    first,
    { ...first, id: 'outer', name: '外袋水洗标' },
    { ...first, id: 'label', name: '水洗标' }
  ]);
  vi.mocked(kindApi.fetchPackagingKinds).mockResolvedValue({ kinds, tasks: [kindTask(['水洗标'])] });
  const groups = [group('one'), group('two')];
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups, etag: '"v1"' });
  vi.mocked(api.writePackagingRequirement).mockResolvedValue({ groups, etag: '"v2"' });
  const { page } = await open(
    `/packaging-purchases/batch?group_ids=group-one&group_ids=group-two&batch_session_id=${session}`
  );
  await kindButton(page, '加进来').trigger('click');
  await flushPromises();
  expect(page.get('.requirement-form label').getComponent(ElSelect).props()).toMatchObject({
    modelValue: 'one',
    disabled: true
  });
  const material = selectNamed(page, '实际包材');
  expect(material.props('modelValue')).toBe('label');
  expect(material.findAllComponents(ElOption)[0].props('label')).toBe('水洗标');
  await chooseActualCarton(page);
  await page.get('input[aria-label="包材需求量"]').setValue('4');
  vi.mocked(kindApi.fetchPackagingKinds).mockResolvedValue({ kinds, tasks: [kindTask([])] });
  await button(page, '保存需求').trigger('click');
  await flushPromises();
  expect(api.writePackagingRequirement).toHaveBeenCalledTimes(1);
  expect(page.find('.requirement-form').exists()).toBe(false);
  expect(page.text()).not.toContain('BOM 里没录的包材');
});

it('常用包材的种类能在页面上改，没写认哪些字就按名称认', async () => {
  vi.mocked(kindApi.fetchPackagingKinds).mockResolvedValue({ kinds, tasks: [kindTask(['说明书'])] });
  vi.mocked(api.fetchPackagingPurchasePage).mockResolvedValue({ groups: [group('one')], etag: '"v1"' });
  const { page } = await open(`/packaging-purchases/batch?group_ids=group-one&batch_session_id=${session}`);
  await button(page, '设置常用包材').trigger('click');
  await button(page, '加一类').trigger('click');
  await page.get('input[aria-label="第 1 行认哪些字"]').setValue('说明书、安装图');
  await page.get('input[aria-label="第 3 行名称"]').setValue('吊卡');
  vi.mocked(kindApi.savePackagingKinds).mockResolvedValue(kinds);
  await page.get('[data-testid="save-kinds"]').trigger('click');
  await flushPromises();
  expect(kindApi.savePackagingKinds).toHaveBeenCalledWith([
    { ...kinds[0], keywords: ['说明书', '安装图'] },
    kinds[1],
    { name: '吊卡', keywords: ['吊卡'], excluded: [] }
  ]);
  expect(kindApi.fetchPackagingKinds).toHaveBeenCalledTimes(2);
  expect(page.find('[data-testid="save-kinds"]').exists()).toBe(false);
});
