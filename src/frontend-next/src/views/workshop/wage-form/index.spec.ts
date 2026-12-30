import { nextTick } from 'vue';
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WageForm from './index.vue';

const api = vi.hoisted(() => ({
  create: vi.fn(),
  createChange: vi.fn(),
  context: vi.fn(),
  detail: vi.fn(),
  history: vi.fn(),
  submit: vi.fn(),
  update: vi.fn()
}));
const store = vi.hoisted(() => ({ save: vi.fn() }));
const editor = vi.hoisted(() => ({ open: vi.fn() }));
const router = vi.hoisted(() => ({ back: vi.fn(), push: vi.fn(), replace: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { is_superuser: true }, permissions: new Set<string>() }));
const route = vi.hoisted(() => ({ params: {} as Record<string, string>, query: {} as Record<string, string> }));

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => router
}));
vi.mock('@/api/workshopReporting', () => ({
  createWageScheme: api.create,
  createWageSchemeChange: api.createChange,
  fetchReportingContext: api.context,
  fetchWageScheme: api.detail,
  fetchWageSchemeHistory: api.history,
  submitWageScheme: api.submit,
  updateWageScheme: api.update
}));
vi.mock('@/api/operationSchemes', () => ({ saveOperationPrices: store.save }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: auth.user, hasPermission: (name: string) => auth.permissions.has(name) })
}));

const wrappers: ReturnType<typeof mount>[] = [];

function reportingContext(productIds: string[]) {
  const scheduleProducts = productIds.map(id => ({
    id,
    task_number: `TASK-${id}`,
    production_task_id: `task-${id}`,
    order_number: `ORDER-${id}`,
    product_name: `产品-${id}`,
    product_number: id,
    product_code: `CODE-${id}`,
    product_line_id: `line-${id}`,
    order_quantity: '100'
  }));
  return {
    schedule_product: scheduleProducts[0] || null,
    schedule_products: scheduleProducts,
    workshops: [{ id: 'workshop-1', name: '装配车间' }],
    crafts: [{ id: 'craft-1', name: '装配', workshop_id: 'workshop-1', plan_category: null as string | null }],
    operations: [
      {
        id: 'operation-1',
        operation_number: 'GX-001',
        product_name: '标准工序品名',
        name: '切管',
        craft_id: 'craft-1',
        unit_id: 'unit-1' as string | null,
        unit_name: '件' as string | null,
        unit_price: null as string | null,
        times_per_product: null as number | null
      }
    ]
  };
}

function metalReportingContext(productIds: string[]) {
  const context = reportingContext(productIds);
  context.workshops[0] = { id: 'workshop-1', name: '金工车间' };
  context.crafts[0] = { ...context.crafts[0], name: '管材加工', plan_category: null };
  context.operations.push({
    id: 'operation-2',
    operation_number: 'GX-002',
    product_name: '另一个目录品名',
    name: '弯管',
    craft_id: 'craft-1',
    unit_id: null,
    unit_name: null,
    unit_price: null,
    times_per_product: null
  });
  return {
    ...context,
    bom_items: [
      {
        id: 'bom-line-1',
        component_identity: 'component-1',
        name: '前脚管',
        material: '铁',
        specification: '20*1.0*500',
        label: '前脚管-铁-20*1.0*500',
        display_label: '前脚管-铁-20*1.0*500-500mm',
        source_type: 'METAL',
        pieces_per_product: 2,
        component_kind: '',
        parts_per_product: null,
        pieces_per_part: null,
        unit: '支',
        cutting_sets_per_product: null,
        cutting_pieces_per_set: null
      }
    ]
  };
}

function componentReportingContext(category: 'CUTTING' | 'SEWING') {
  const context = reportingContext(['product-a']);
  context.workshops[0] = { id: 'workshop-1', name: category === 'CUTTING' ? '裁剪车间' : '车缝车间' };
  context.crafts[0] = {
    ...context.crafts[0],
    name: category === 'CUTTING' ? '裁剪' : '车缝',
    plan_category: category
  };
  context.operations[0] = {
    ...context.operations[0],
    name: category === 'CUTTING' ? '裁片裁剪' : '整套车缝'
  };
  return {
    ...context,
    bom_items: [
      {
        id: 'cut-piece-1',
        component_identity: 'cut-piece-identity',
        name: '椅面裁片',
        material: '布',
        specification: 'A款',
        label: '椅面裁片-A款',
        source_type: 'CUTTING',
        component_kind: 'CUT_PIECE',
        pieces_per_product: null,
        parts_per_product: 2,
        pieces_per_part: 3,
        unit: '片',
        cutting_sets_per_product: null,
        cutting_pieces_per_set: null
      },
      {
        id: 'sewn-part-1',
        component_identity: 'sewn-part-identity',
        name: '椅面部位',
        material: '布',
        specification: 'A款',
        label: '椅面部位-A款',
        source_type: 'CUTTING',
        component_kind: 'SEWN_PART',
        pieces_per_product: null,
        parts_per_product: 2,
        pieces_per_part: null,
        unit: '套',
        cutting_sets_per_product: null,
        cutting_pieces_per_set: null
      }
    ]
  };
}

function historyScheme() {
  return {
    id: 'history-1',
    scheme_number: 'GJ-HISTORY',
    workshop: { id: 'workshop-1', name: '金工车间' },
    crafts: [{ id: 'craft-1', name: '管材加工' }],
    operation_product_name: '管材加工',
    production_task: { task_number: 'TASK-HISTORY' },
    product: { name: '历史产品', code: 'ERP-001', number: 'ITEM-001', specification: '60×40cm' },
    effective_from: '2026-10-01',
    effective_to: null,
    created_at: '2026-11-04T01:23:45Z',
    declared_total: '1.2500',
    lines: [
      {
        bom_component_identity: 'other-product-component',
        display_name: '前脚管-铁-20*1.0*500',
        craft_id: 'craft-1',
        operation_id: 'operation-1',
        counting_mode: 'PIECE',
        production_description: '历史制作说明',
        declared_price: '1.25',
        note: '历史备注',
        status: 'ACTIVE'
      }
    ]
  };
}

async function openMetalHistory(context = metalReportingContext(['product-a'])) {
  api.context.mockResolvedValue(context);
  const wrapper = await render();
  productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
  await flushPromises();
  workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
  await flushPromises();
  await wrapper.find('[data-testid="choose-history"]').trigger('click');
  await flushPromises();
  return wrapper;
}

async function applyFirstHistory(wrapper: ReturnType<typeof mount>) {
  const button = wrapper.findAllComponents({ name: 'ElButton' }).find(item => item.text() === '引用');
  if (!button) throw new Error('找不到历史引用按钮');
  button.vm.$emit('click', new MouseEvent('click'));
  await flushPromises();
}

async function render(attachTo?: HTMLElement) {
  const wrapper = mount(WageForm, {
    attachTo,
    global: {
      plugins: [ElementPlus],
      stubs: {
        SchemeEditor: {
          emits: ['saved', 'editing'],
          methods: { open: editor.open },
          template: `<button data-testid="stub-scheme-saved" @click="$emit('saved', '标准工序品名')">存好方案</button>`
        },
        OperationSchemes: {
          props: ['craftId', 'selected', 'selectable'],
          emits: ['select', 'changed', 'editing'],
          data: () => ({ names: [] as string[] }),
          async created() {
            await (this as unknown as { load: () => Promise<void> }).load();
          },
          methods: {
            async load(this: { craftId: string; names: string[] }) {
              const context = await api.context.mock.results.at(-1)?.value;
              const own = context.operations.filter((item: { craft_id: string }) => item.craft_id === this.craftId);
              this.names = [...new Set<string>(own.map((item: { product_name: string }) => item.product_name))].sort();
            }
          },
          template: `
            <div data-testid="operation-manager-stub" :data-craft="craftId" :data-selected="selected" :data-selectable="selectable">
              <button v-for="name in names" :key="name" data-testid="stub-select-scheme" @click="$emit('select', name)">{{ name }}</button>
              <button data-testid="stub-schemes-changed" @click="$emit('changed', '复制的方案')">刷新方案</button>
            </div>
          `
        }
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}

function productSelect(wrapper: ReturnType<typeof mount>) {
  return selectByTestId(wrapper, 'wage-task-select');
}

function workshopSelect(wrapper: ReturnType<typeof mount>) {
  return selectByTestId(wrapper, 'wage-workshop-select');
}

function selectByTestId(wrapper: ReturnType<typeof mount>, testId: string) {
  const select = wrapper.findAllComponents(ElSelect).find(item => item.attributes('data-testid') === testId);
  if (!select) throw new Error(`找不到下拉框：${testId}`);
  return select;
}

async function pickParts(wrapper: ReturnType<typeof mount>, ids: string[]) {
  const select = selectByTestId(wrapper, 'wage-part-select');
  select.vm.$emit('update:modelValue', ids);
  select.vm.$emit('visible-change', false);
  await flushPromises();
}

async function pickOperationScheme(wrapper: ReturnType<typeof mount>, name = '标准工序品名') {
  await wrapper.get('[data-testid="choose-operation-scheme"]').trigger('click');
  await flushPromises();
  const button = [...document.body.querySelectorAll<HTMLButtonElement>('[data-testid="stub-select-scheme"]')].find(
    item => item.textContent?.trim() === name
  );
  if (!button) throw new Error(`找不到可选方案：${name}`);
  button.click();
  await flushPromises();
}

function pricedContext() {
  const context = reportingContext(['product-a']);
  const [first] = context.operations;
  context.operations = [
    { ...first!, unit_price: '0.0400', times_per_product: 3 },
    { ...first!, id: 'operation-2', name: '套袋', unit_price: null, times_per_product: null }
  ];
  return context;
}

/** 方案里有两道工序，只有第一道定过价 */
async function openPriced() {
  route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
  api.context.mockResolvedValue(pricedContext());
  const wrapper = await render();
  await pickOperationScheme(wrapper);
  return wrapper;
}

const rowTexts = (wrapper: ReturnType<typeof mount>, testId: string) =>
  wrapper.findAll<HTMLInputElement>(`input[data-testid="${testId}"]`).map(item => item.element.value);

async function submitForm(wrapper: ReturnType<typeof mount>) {
  api.create.mockResolvedValue({ data: { id: 'scheme-new' }, etag: '"1"' });
  api.submit.mockResolvedValue({ data: { id: 'scheme-new' }, etag: '"2"' });
  await wrapper.get('[data-testid="submit-wage"]').trigger('click');
  await flushPromises();
}

function declaredPriceInput(wrapper: ReturnType<typeof mount>) {
  const input = wrapper
    .findAllComponents({ name: 'ElInput' })
    .find(
      item =>
        (item.props('inputmode') === 'decimal' || item.attributes('inputmode') === 'decimal') &&
        item.props('modelValue') === ''
    );
  if (!input) throw new Error('找不到申报工价输入框');
  return input;
}

function inputByTestId(wrapper: ReturnType<typeof mount>, testId: string) {
  const marker = wrapper.find(`[data-testid="${testId}"]`);
  if (!marker.exists()) throw new Error(`找不到输入框：${testId}`);
  return marker;
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.user.is_superuser = true;
  auth.permissions.clear();
  route.params = {};
  route.query = {};
  api.context.mockResolvedValue(reportingContext(['product-a', 'product-b']));
});

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.restoreAllMocks();
});

describe('工价方案产品上下文切换', () => {
  it('向下键聚焦下一行同列的申报工价输入框', async () => {
    const wrapper = await render(document.body);
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    await pickOperationScheme(wrapper);
    await wrapper.get('[data-testid="add-line"]').trigger('click');
    const prices = wrapper
      .findAll('[data-testid="wage-lines"] .el-table__row')
      .map(row => row.get<HTMLInputElement>('input[inputmode="decimal"]'));
    expect(prices).toHaveLength(2);
    prices[0].element.focus();
    await prices[0].trigger('keydown', { key: 'ArrowDown' });
    expect(document.activeElement).toBe(prices[1].element);
  });

  it('选择车间和工艺后才可打开工序管理', async () => {
    const wrapper = await render();
    const warning = vi.spyOn(ElMessage, 'warning');
    const manageOperations = wrapper.get('[data-testid="add-operation-button"]');

    expect(manageOperations.text()).toBe('编辑工序');
    await manageOperations.trigger('click');

    expect(warning).toHaveBeenCalledWith('请先选择车间和工艺。');
    expect(editor.open).not.toHaveBeenCalled();
  });

  it('管理工序使用当前范围并刷新上下文但保留已有明细', async () => {
    const wrapper = await render();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await nextTick();
    selectByTestId(wrapper, 'wage-craft-select').vm.$emit('update:modelValue', 'craft-1');
    await nextTick();
    await wrapper.find('[data-testid="add-line"]').trigger('click');
    await nextTick();
    await wrapper.find('[data-testid="add-operation-button"]').trigger('click');
    await nextTick();

    const manager = document.body.querySelector<HTMLElement>('[data-testid="operation-manager-stub"]');
    expect(manager?.dataset.craft).toBe('craft-1');
    expect(manager?.dataset.selected).toBe('');
    // 普通大小的窗口，不再占满全屏，免得看着像跳到了生产配置
    const dialog = manager?.closest('[role="dialog"]');
    expect(dialog?.textContent).toContain('选择或新建方案');
    expect(dialog?.classList.contains('is-maximized')).toBe(false);

    document.body.querySelector<HTMLButtonElement>('[data-testid="stub-schemes-changed"]')?.click();
    await flushPromises();
    expect(api.context).toHaveBeenCalledTimes(2);
    expect(document.body.querySelector('[data-testid="operation-manager-stub"]')).not.toBeNull();
    expect(router.push).not.toHaveBeenCalled();
    expect(wrapper.findAll('[data-testid="wage-lines"] .el-table__row')).toHaveLength(1);
  });

  it('卡片选用回填工价表单，重新打开定位已选方案', async () => {
    const wrapper = await render();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    await pickOperationScheme(wrapper);
    expect(wrapper.get('[data-testid="choose-operation-scheme"]').text().trim()).toBe('标准工序品名');
    expect(wrapper.find('[data-testid="choose-metal-operations"]').exists()).toBe(false);
    expect(document.body.querySelector('[data-testid="operation-manager-stub"]')).toBeNull();
    await wrapper.get('[data-testid="choose-operation-scheme"]').trigger('click');
    await nextTick();
    const manager = document.body.querySelector<HTMLElement>('[data-testid="operation-manager-stub"]');
    expect(manager?.dataset.selected).toBe('标准工序品名');
  });

  it('选用方案后单价、次数、总价直接带入，不用再填就能提交', async () => {
    const wrapper = await openPriced();
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['0.04', '']);
    expect(rowTexts(wrapper, 'wage-times')).toEqual(['3', '1']);
    expect(wrapper.findAll('[data-testid="wage-line-total"]').map(item => item.text())).toEqual(['0.12', '—']);
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0.12');
    expect(wrapper.find('[data-testid="save-prices"]').exists()).toBe(false);
    await submitForm(wrapper);
    expect(api.create.mock.calls[0]![0].lines).toEqual([
      expect.objectContaining({ operation_id: 'operation-1', unit_price: '0.04', times_per_product: 3 })
    ]);
    expect(store.save).not.toHaveBeenCalled();
  });

  it('改过的单价和次数提交后存回方案，取消勾选就不存', async () => {
    const wrapper = await openPriced();
    await wrapper.findAll<HTMLInputElement>('input[aria-label="每件做几次"]')[0]!.setValue('4');
    await wrapper.findAll<HTMLInputElement>('input[aria-label="单价"]')[1]!.setValue('0.03');
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0.19');
    await submitForm(wrapper);
    expect(store.save).toHaveBeenCalledExactlyOnceWith('craft-1', [
      { id: 'operation-1', unit_price: '0.04', times_per_product: 4 },
      { id: 'operation-2', unit_price: '0.03', times_per_product: 1 }
    ]);

    store.save.mockClear();
    const other = await openPriced();
    await other.findAll<HTMLInputElement>('input[aria-label="单价"]')[1]!.setValue('0.03');
    await other.get('[data-testid="save-prices"] input').setValue(false);
    await submitForm(other);
    expect(store.save).not.toHaveBeenCalled();
  });

  it('同一道工序填了两种单价，不知道存哪个就不存', async () => {
    const wrapper = await openPriced();
    await wrapper.get('[data-testid="add-line"]').trigger('click');
    const selects = wrapper
      .findAllComponents(ElSelect)
      .filter(item => item.attributes('data-testid') === 'wage-operation-select');
    selects[2]!.vm.$emit('update:modelValue', 'operation-1');
    selects[2]!.vm.$emit('change', 'operation-1');
    await nextTick();
    expect(rowTexts(wrapper, 'wage-unit-price')[2]).toBe('0.04');
    await wrapper.findAll<HTMLInputElement>('input[aria-label="单价"]')[2]!.setValue('0.09');
    expect(wrapper.find('[data-testid="save-prices"]').exists()).toBe(false);
  });

  it('直接编辑当前方案，存完留在本页：新工序补上，自己改过的价不动', async () => {
    const wrapper = await openPriced();
    await wrapper.findAll<HTMLInputElement>('input[aria-label="单价"]')[0]!.setValue('0.05');
    await wrapper.get('[data-testid="add-operation-button"]').trigger('click');
    await nextTick();
    expect(editor.open).toHaveBeenCalledWith({ craftId: 'craft-1', craftName: '装配', name: '标准工序品名' });
    const context = pricedContext();
    context.operations[0]!.unit_price = '0.0600';
    context.operations[1]!.unit_price = '0.0200';
    context.operations.push({ ...context.operations[1]!, id: 'operation-3', name: '装箱', unit_price: '0.1000' });
    api.context.mockResolvedValue(context);
    await wrapper.get('[data-testid="stub-scheme-saved"]').trigger('click');
    await flushPromises();
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['0.05', '0.02', '0.1']);
    expect(router.push).not.toHaveBeenCalled();
  });

  it('车缝只有一个部位在本厂做时自动选上，写明颜色和订单数量，没定价的工序照样可以不做', async () => {
    const context = componentReportingContext('SEWING');
    const part = context.bom_items[1]!;
    const color = (id: string, name: string, quantity: number) => ({
      id,
      color: name,
      material: '',
      quantity,
      unit: '把'
    });
    Object.assign(part, {
      label: '椅面',
      task_quantities: { a: 1200, b: 800 },
      variants: [{ label: '椅面', products: [color('a', '暗军绿', 1200), color('b', '藏青', 800)] }]
    });
    context.bom_items = [part];
    Object.assign(context.operations[0]!, { unit_price: '0.5000', times_per_product: 1 });
    context.operations.push({ ...context.operations[0]!, id: 'operation-2', name: '包边', unit_price: null });
    api.context.mockResolvedValue(context);
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = await render(document.body);
    await pickOperationScheme(wrapper);
    const parts = wrapper
      .findAllComponents(ElSelect)
      .filter(item => item.attributes('data-testid') === 'bom-display-select');
    expect(parts.map(item => item.props('modelValue'))).toEqual(['sewn-part-1', 'sewn-part-1']);
    expect(wrapper.findAll('[data-testid="order-quantity"]').map(item => item.text())).toEqual([
      '2,000 把',
      '2,000 把'
    ]);
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0.5');
    await parts[0]!.get('.el-select__wrapper').trigger('click');
    await flushPromises();
    const [seat] = parts[0]!.findAllComponents({ name: 'ElOption' });
    expect(seat!.text()).toBe('椅面');
    const picker = selectByTestId(wrapper, 'wage-part-select');
    expect(picker.findAllComponents({ name: 'ElOption' }).map(item => item.text())).toEqual(['椅面']);
    await submitForm(wrapper);
    expect(api.create.mock.calls[0]![0].lines).toEqual([
      expect.objectContaining({ operation_id: 'operation-1', bom_line_id: 'sewn-part-1', display_name: '椅面' })
    ]);
    expect(api.create.mock.calls[0]![0].lines[0]).not.toHaveProperty('seededBomLineId');
  });

  it('车缝带出了单价、还没选部位的不算，并写明有几道', async () => {
    const context = componentReportingContext('SEWING');
    Object.assign(context.operations[0]!, { unit_price: '0.5000', times_per_product: 1 });
    context.bom_items.push({ ...context.bom_items[1]!, id: 'sewn-part-2', name: '外袋', label: '外袋' });
    api.context.mockResolvedValue(context);
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = await render();
    expect(document.body.querySelector('[data-testid="operation-manager-stub"]')).toBeNull();
    await pickParts(wrapper, ['sewn-part-1', 'sewn-part-2']);
    expect(document.body.querySelector('[data-testid="operation-manager-stub"]')).not.toBeNull();
    await pickOperationScheme(wrapper);
    expect(wrapper.get('[data-testid="wage-skipped"]').text()).toContain('还有 1 道没选部位');
    expect(wrapper.get('[data-testid="required-quantity"]').text()).toBe('先选部位');
    expect(wrapper.get('[data-testid="wage-total"]').text()).not.toContain('0.5');
    selectByTestId(wrapper, 'bom-display-select').vm.$emit('update:modelValue', 'sewn-part-1');
    await nextTick();
    expect(wrapper.find('[data-testid="wage-skipped"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0.5');
  });

  it('排产产品选项显示产品编码', async () => {
    const wrapper = await render();
    const option = productSelect(wrapper).findAllComponents({ name: 'ElOption' })[0];
    expect(option.props('label')).toBe('TASK-product-a · 产品-product-a（CODE-product-a）');
  });

  it('选择车间前不查询历史，历史请求及列表只保留当前车间', async () => {
    const first = await render();
    await first.find('[data-testid="choose-history"]').trigger('click');
    expect(api.history).not.toHaveBeenCalled();
    const source = historyScheme();
    api.history.mockResolvedValue({
      data: [source, { ...source, id: 'other', workshop: { id: 'workshop-other', name: '其他车间' } }]
    });
    const wrapper = await openMetalHistory();
    expect(api.history).toHaveBeenCalledWith({ workshop_id: 'workshop-1', page: 1, page_size: 100 });
    const table = wrapper.findAllComponents({ name: 'ElTable' }).find(item => item.props('height') === '540')!;
    expect(table.props('data')).toEqual([source]);
  });

  it('跨产品引用时按唯一完整名称对应当前 BOM，并提交当前部件与历史工价', async () => {
    api.history.mockResolvedValue({ data: [historyScheme()] });
    api.create.mockResolvedValue({ data: { id: 'scheme-new' }, etag: '"1"' });
    api.submit.mockResolvedValue({ data: { id: 'scheme-new' }, etag: '"2"' });
    const wrapper = await openMetalHistory();
    await applyFirstHistory(wrapper);
    expect(selectByTestId(wrapper, 'metal-bom-display-select').props('modelValue')).toBe('bom-line-1');
    expect(wrapper.text()).toContain('200');
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        history_source_scheme_id: 'history-1',
        lines: [
          expect.objectContaining({
            bom_line_id: 'bom-line-1',
            display_name: '前脚管-铁-20*1.0*500',
            declared_price: '1.25',
            production_description: '历史制作说明'
          })
        ]
      })
    );
  });

  it('同部件编号优先匹配，并使用当前 BOM 已更新的名称', async () => {
    const source = historyScheme();
    source.lines[0].bom_component_identity = 'component-1';
    source.lines[0].display_name = '旧名称';
    api.history.mockResolvedValue({ data: [source] });
    const wrapper = await openMetalHistory();
    await applyFirstHistory(wrapper);
    expect(selectByTestId(wrapper, 'metal-bom-display-select').props('modelValue')).toBe('bom-line-1');
    expect(selectByTestId(wrapper, 'metal-bom-display-select').text()).toContain('前脚管-铁-20*1.0*500');
  });

  it('历史数据用生产任务单号开头，展示产品标识、创建时间、工价和启用工序数', async () => {
    const source = historyScheme();
    const line = source.lines[0];
    source.lines.push(
      { ...line, display_name: '同工序的另一个部件' },
      { ...line, operation_id: 'operation-disabled', status: 'INACTIVE' }
    );
    source.declared_total = '2.5000';
    api.history.mockResolvedValue({ data: [source] });
    await openMetalHistory();

    const dialog = document.body.querySelector('[role="dialog"][aria-label="引用历史批准工价"]');
    expect(dialog).not.toBeNull();
    const headers = [...dialog!.querySelectorAll('.el-table__header th .cell')].map(cell => cell.textContent?.trim());
    expect(headers).toEqual([
      '生产任务单号',
      '产品',
      '产品编码',
      '货号',
      '规格',
      '创建时间',
      '工价合计',
      '工序数',
      '操作'
    ]);
    const cells = [...dialog!.querySelectorAll('.el-table__row td .cell')].map(cell => cell.textContent?.trim());
    expect(cells).toEqual([
      'TASK-HISTORY',
      '历史产品',
      'ERP-001',
      'ITEM-001',
      '60×40cm',
      '2026-11-04 09:23',
      '¥2.5',
      '1 道',
      '引用'
    ]);
  });

  it.each(['duplicate', 'different-spec'])('BOM 匹配不唯一或规格不同时不自动套用：%s', async kind => {
    const context = metalReportingContext(['product-a']);
    if (kind === 'duplicate')
      context.bom_items.push({ ...context.bom_items[0], id: 'duplicate', component_identity: 'duplicate' });
    else context.bom_items[0].label = '前脚管-铁-20*1.0*600';
    api.history.mockResolvedValue({ data: [historyScheme()] });
    const warning = vi.spyOn(ElMessage, 'warning');
    const wrapper = await openMetalHistory(context);
    await applyFirstHistory(wrapper);
    const select = selectByTestId(wrapper, 'metal-bom-display-select');
    expect(select.props('modelValue')).toBeNull();
    expect(select.props('placeholder')).toContain('未匹配：前脚管-铁-20*1.0*500');
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('1 条名称 / 部位未能唯一对应'));
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();
    expect(api.create).not.toHaveBeenCalled();
  });

  it('切换车间后丢弃旧车间的迟到历史响应', async () => {
    let resolve!: (value: unknown) => void;
    api.history.mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const wrapper = await openMetalHistory();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'other-workshop');
    await flushPromises();
    resolve({ data: [historyScheme()] });
    await flushPromises();
    const dialog = wrapper.findComponent({ name: 'AppWindowDialog' });
    expect(dialog.props('modelValue')).toBe(false);
    expect(wrapper.findAllComponents({ name: 'ElButton' }).some(item => item.text() === '引用')).toBe(false);
  });

  it('新增页从未选择到首次选择产品时重新请求对应上下文', async () => {
    const wrapper = await render();

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();

    expect(api.context).toHaveBeenNthCalledWith(1, undefined);
    expect(api.context).toHaveBeenNthCalledWith(2, 'product-a', 'wage_scheme', {
      craft_id: undefined,
      group_id: undefined
    });
    const facts = wrapper.get('[data-testid="product-facts"]').text();
    for (const text of ['ORDER-product-a', '产品-product-a', 'CODE-product-a']) expect(facts).toContain(text);
  });

  it('快速连续切换产品时忽略较早请求的迟到响应', async () => {
    const wrapper = await render();
    let resolveFirst!: (value: ReturnType<typeof reportingContext>) => void;
    let resolveLatest!: (value: ReturnType<typeof reportingContext>) => void;
    api.context
      .mockImplementationOnce(
        () =>
          new Promise(resolve => {
            resolveFirst = resolve;
          })
      )
      .mockImplementationOnce(
        () =>
          new Promise(resolve => {
            resolveLatest = resolve;
          })
      );

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await nextTick();
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-b');
    await nextTick();

    resolveLatest(reportingContext(['latest-product']));
    await flushPromises();
    resolveFirst(reportingContext(['stale-product']));
    await flushPromises();

    const productIds = wrapper.findAllComponents({ name: 'ElOption' }).map(option => option.props('value'));
    expect(api.context).toHaveBeenCalledWith('product-a', 'wage_scheme', { craft_id: undefined, group_id: undefined });
    expect(api.context).toHaveBeenCalledWith('product-b', 'wage_scheme', { craft_id: undefined, group_id: undefined });
    expect(productIds).toContain('latest-product');
    expect(productIds).not.toContain('stale-product');
  });

  it('底部只有返回和提交，明细列出单价、次数和总价', async () => {
    const wrapper = await render();
    expect(wrapper.findAll('[data-testid="form-actions"] button').map(button => button.text())).toEqual([
      '返回',
      '提交'
    ]);
    expect(wrapper.findAll('[data-testid="wage-lines"] thead th').map(cell => cell.text())).toEqual([
      '名称 / 部位',
      '申报工序',
      '颜色',
      '订单数量',
      '应做数量',
      '制作工序描述',
      '单价',
      '每件做几次',
      '每件总价',
      '以往工价',
      '修改工价',
      '状态',
      '备注',
      '操作'
    ]);
    expect(selectByTestId(wrapper, 'wage-craft-select').props('multiple')).not.toBe(true);
  });

  it('工价合计最多显示三位小数并去掉末尾零', async () => {
    const wrapper = await render();
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await nextTick();
    await wrapper.find('[data-testid="add-line"]').trigger('click');
    await nextTick();
    expect(wrapper.findAll('[data-testid="wage-lines"] .el-table__row')).toHaveLength(1);

    const priceInput = declaredPriceInput(wrapper);
    priceInput.vm.$emit('update:modelValue', '1.1000');
    await nextTick();
    expect(wrapper.find('[data-testid="wage-total"]').text()).toContain('¥1.1');

    priceInput.vm.$emit('update:modelValue', '1.1236');
    await nextTick();
    expect(wrapper.find('[data-testid="wage-total"]').text()).toContain('¥1.124');
  });

  it('金工单工艺自动选中，隐藏工序品名并使用全部管材工序和 BOM 部件材质规格', async () => {
    api.context.mockResolvedValue(metalReportingContext(['product-a']));
    const wrapper = await render();

    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();

    const craftSelect = selectByTestId(wrapper, 'wage-craft-select');
    expect(craftSelect.props('modelValue')).toBe('craft-1');
    expect(wrapper.find('[data-testid="choose-operation-scheme"]').exists()).toBe(false);

    await wrapper.find('[data-testid="add-line"]').trigger('click');
    await nextTick();

    const operationSelect = selectByTestId(wrapper, 'wage-operation-select');
    const operationValues = operationSelect
      .findAllComponents({ name: 'ElOption' })
      .map(option => option.props('value'));
    expect(operationValues).toEqual(['operation-1', 'operation-2']);
    const unitlessOperation = operationSelect.findAllComponents({ name: 'ElOption' })[1];
    expect(unitlessOperation.props('disabled')).not.toBe(true);
    expect(unitlessOperation.props('label')).toBe('弯管');
    const bomSelect = selectByTestId(wrapper, 'metal-bom-display-select');
    expect(bomSelect.exists()).toBe(true);
    expect(bomSelect.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual([
      '前脚管-铁-20*1.0*500-500mm'
    ]);
    expect(bomSelect.props('placeholder')).toBe('选择部件、材质和规格');
  });

  it.each(['craft-1', ''])('从金工计划新建时自动打开工价选择，支持取消和补选（工艺参数 %s）', async craftId => {
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: craftId };
    api.context.mockResolvedValue(metalReportingContext(['product-a']));
    const wrapper = await render(document.body);
    const picker = () => new DOMWrapper(document.body).find('[role="dialog"][aria-label="选择金工工序"]');
    expect(picker().get('h3').text()).toContain('前脚管');
    await picker()
      .findAll('button')
      .find(button => button.text() === '取消')!
      .trigger('click');
    await flushPromises();
    expect(picker().exists()).toBe(false);
    await wrapper.get('[data-testid="choose-metal-operations"]').trigger('click');
    await flushPromises();
    expect(picker().get('h3').text()).toContain('前脚管');
  });

  it.each(['CUTTING', 'SEWING', 'ASSEMBLY'] as const)(
    '从 %s 作业计划新建时自动打开方案，选用后带出工序',
    async category => {
      route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
      const context = category === 'ASSEMBLY' ? reportingContext(['product-a']) : componentReportingContext(category);
      context.crafts[0].plan_category = category;
      api.context.mockResolvedValue(context);
      const wrapper = await render(document.body);
      const body = new DOMWrapper(document.body);
      const manager = body.get('[data-testid="operation-manager-stub"]');
      expect(manager.attributes('data-craft')).toBe('craft-1');
      expect(body.find('[aria-label="选择金工工序"]').exists()).toBe(false);
      expect(wrapper.findAll('[data-testid="wage-lines"] .el-table__row')).toHaveLength(0);
      await manager.get('[data-testid="stub-select-scheme"]').trigger('click');
      await flushPromises();
      expect(body.find('[data-testid="operation-manager-stub"]').exists()).toBe(false);
      expect(wrapper.get('[data-testid="choose-operation-scheme"]').text()).toBe('标准工序品名');
      expect(selectByTestId(wrapper, 'wage-operation-select').props('modelValue')).toBe('operation-1');
    }
  );

  it('手动新建等选好任务单和唯一工艺后再弹出，关闭后可重新选择', async () => {
    const wrapper = await render(document.body);
    const body = new DOMWrapper(document.body);
    const manager = () => body.find('[data-testid="operation-manager-stub"]');
    expect(manager().exists()).toBe(false);
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    expect(manager().exists()).toBe(false);
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    expect(manager().exists()).toBe(true);
    await body.get('[role="dialog"] button[aria-label="关闭"]').trigger('click');
    await flushPromises();
    expect(manager().exists()).toBe(false);
    expect(wrapper.findAll('[data-testid="wage-lines"] .el-table__row')).toHaveLength(0);
    await wrapper.get('[data-testid="choose-operation-scheme"]').trigger('click');
    await flushPromises();
    expect(manager().exists()).toBe(true);
  });

  it('同车间从裁剪切到车缝后，重新选用同名方案带出车缝工序', async () => {
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1' };
    const context = componentReportingContext('CUTTING');
    context.crafts.push({ id: 'craft-2', name: '车缝', workshop_id: 'workshop-1', plan_category: 'SEWING' });
    context.operations.push({ ...context.operations[0], craft_id: 'craft-2', id: 'operation-2', name: '整套车缝' });
    api.context.mockResolvedValue(context);
    const wrapper = await render(document.body);
    const body = new DOMWrapper(document.body);
    expect(body.find('[data-testid="operation-manager-stub"]').exists()).toBe(false);
    for (const [craftId, operationId] of [
      ['craft-1', 'operation-1'],
      ['craft-2', 'operation-2']
    ]) {
      selectByTestId(wrapper, 'wage-craft-select').vm.$emit('update:modelValue', craftId);
      await flushPromises();
      const manager = body.get('[data-testid="operation-manager-stub"]');
      expect(manager.attributes('data-craft')).toBe(craftId);
      expect(manager.attributes('data-selected')).toBe('');
      await manager.get('[data-testid="stub-select-scheme"]').trigger('click');
      await flushPromises();
      expect(selectByTestId(wrapper, 'wage-operation-select').props('modelValue')).toBe(operationId);
    }
  });

  it.each(['装配修改', '金工修改'])('%s 时两个选择窗口都保持关闭', async mode => {
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    route.params = { schemeId: 'history-1' };
    const context = mode === '金工修改' ? metalReportingContext(['product-a']) : reportingContext(['product-a']);
    api.context.mockResolvedValue(context);
    api.detail.mockResolvedValue({
      data: {
        ...historyScheme(),
        schedule_product_id: 'product-a',
        status: 'DRAFT',
        workshop: context.workshops[0],
        crafts: context.crafts,
        operation_product_name: context.operations[0].product_name
      },
      etag: 'v1'
    });
    const wrapper = await render(document.body);
    expect(wrapper.find('[data-testid="choose-metal-operations"]').exists()).toBe(mode === '金工修改');
    expect(document.querySelector('[role="dialog"][aria-label="选择金工工序"]')).toBeNull();
    expect(document.querySelector('[data-testid="operation-manager-stub"]')).toBeNull();
  });

  it('金工按各根管材的工序标签追加明细，保留原有部位和工价', async () => {
    const context = metalReportingContext(['product-a']);
    const frontPipe = context.bom_items[0];
    context.bom_items.push(
      {
        ...frontPipe,
        id: 'bom-line-2',
        component_identity: 'component-2',
        label: '后脚管-铁-22*1.0*600',
        display_label: '后脚管-铁-22*1.0*600-600mm'
      },
      {
        ...frontPipe,
        id: 'bom-line-3',
        component_identity: 'component-3',
        label: '横管-铁-20*1.0*300',
        display_label: '横管-铁-20*1.0*300-300mm'
      }
    );
    context.workshops.push({ id: 'another-workshop', name: '装配车间' });
    context.crafts.push({
      id: 'another-craft',
      workshop_id: 'another-workshop',
      name: '装配',
      plan_category: 'ASSEMBLY'
    });
    context.operations.push({
      ...context.operations[0],
      id: 'another-operation',
      craft_id: 'another-craft',
      name: '包装'
    });
    api.context.mockResolvedValue(context);
    const wrapper = await render(document.body);
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();

    await wrapper.get('[data-testid="add-line"]').trigger('click');
    selectByTestId(wrapper, 'metal-bom-display-select').vm.$emit('update:modelValue', 'bom-line-3');
    selectByTestId(wrapper, 'metal-bom-display-select').vm.$emit('change', 'bom-line-3');
    selectByTestId(wrapper, 'wage-operation-select').vm.$emit('update:modelValue', 'operation-1');
    declaredPriceInput(wrapper).vm.$emit('update:modelValue', '0.75');
    await nextTick();
    const entry = wrapper.get('[data-testid="choose-metal-operations"]');
    const operationIds = () =>
      wrapper
        .findAllComponents(ElSelect)
        .filter(select => select.attributes('data-testid') === 'wage-operation-select')
        .map(select => select.props('modelValue'));
    const dialog = () => new DOMWrapper(document.body).get('[role="dialog"]');
    const pipeGroups = () => dialog().findAll('[data-testid="metal-pipe"]');
    const tagsForPipe = (index: number) => pipeGroups()[index].findAll('button');

    await entry.trigger('click');
    await flushPromises();
    expect(pipeGroups().map(group => group.get('h3').text())).toEqual(
      context.bom_items.map(pipe => pipe.display_label)
    );
    expect(tagsForPipe(0).map(tag => tag.text())).toEqual(['切管', '弯管']);
    expect(tagsForPipe(2)[0].attributes('disabled')).toBeDefined();
    const generate = dialog()
      .findAll('button')
      .find(button => button.text() === '生成明细')!;
    expect(generate.attributes('disabled')).toBeDefined();
    await tagsForPipe(0)[0].trigger('click');
    expect(tagsForPipe(0)[0].attributes('aria-pressed')).toBe('true');
    expect(tagsForPipe(1)[0].attributes('aria-pressed')).toBe('false');
    await dialog()
      .findAll('button')
      .find(button => button.text() === '取消')!
      .trigger('click');
    await flushPromises();
    expect(operationIds()).toEqual(['operation-1']);

    await entry.trigger('click');
    await flushPromises();
    expect(tagsForPipe(0).map(tag => tag.attributes('aria-pressed'))).toEqual(['false', 'false']);
    await tagsForPipe(0)[0].trigger('click');
    await tagsForPipe(0)[1].trigger('click');
    await tagsForPipe(1)[0].trigger('click');
    await dialog()
      .findAll('button')
      .find(button => button.text() === '生成明细')!
      .trigger('click');
    await flushPromises();
    expect(operationIds()).toEqual(['operation-1', 'operation-1', 'operation-2', 'operation-1']);
    expect(
      wrapper
        .findAllComponents(ElSelect)
        .filter(select => select.attributes('data-testid') === 'metal-bom-display-select')
        .map(select => select.props('modelValue'))
    ).toEqual(['bom-line-3', 'bom-line-1', 'bom-line-1', 'bom-line-2']);
    const table = wrapper.get('[data-testid="wage-lines"]');
    const priceColumn = table.findAll('thead th').findIndex(cell => cell.text() === '单价');
    const declaredPrices = table
      .findAll('tbody tr')
      .map(row => row.findAll('td')[priceColumn].get<HTMLInputElement>('input').element.value);
    expect(declaredPrices).toEqual(['0.75', '', '', '']);
    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
  });

  it.each(['CUTTING', 'SEWING'] as const)('%s 工价按部位算，只有一个部位时自动选上', async category => {
    api.context.mockResolvedValue(componentReportingContext(category));
    const wrapper = await render();
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    expect(selectByTestId(wrapper, 'wage-part-select').props('modelValue')).toEqual(['sewn-part-1']);
    await pickOperationScheme(wrapper);
    const bomSelect = selectByTestId(wrapper, 'bom-display-select');
    expect(
      bomSelect.findAllComponents({ name: 'ElOption' }).map(option => [option.props('value'), option.props('label')])
    ).toEqual([['sewn-part-1', '椅面部位-A款']]);
    expect(bomSelect.props('modelValue')).toBe('sewn-part-1');
    expect(wrapper.get('[data-testid="required-quantity"]').text()).toBe('200');
    expect(wrapper.get('[data-testid="counting-mode"]').text()).toBe('按套');
  });

  /** 椅面、左扶手、外袋三个部位；方案里有“整套”和“外袋”两道工序，都定了价 */
  async function openCutting(parts: string[]) {
    const context = componentReportingContext('CUTTING');
    const [, seat] = context.bom_items;
    context.bom_items = [
      { ...seat!, id: 'seat', name: '椅面', label: '椅面', parts_per_product: 1 },
      { ...seat!, id: 'arm', component_identity: 'arm', name: '左扶手', label: '左扶手', parts_per_product: 1 },
      { ...seat!, id: 'bag', component_identity: 'bag', name: '外袋', label: '外袋', parts_per_product: 2 }
    ];
    const [cut] = context.operations;
    context.operations = [
      { ...cut!, name: '整套', unit_price: '0.1650', times_per_product: 1 },
      { ...cut!, id: 'operation-bag', name: '外袋', unit_price: '0.0300', times_per_product: 1 }
    ];
    api.context.mockResolvedValue(context);
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = await render();
    await pickParts(wrapper, parts);
    await pickOperationScheme(wrapper);
    return wrapper;
  }
  const partValues = (wrapper: ReturnType<typeof mount>) =>
    wrapper
      .findAllComponents(ElSelect)
      .filter(item => item.attributes('data-testid') === 'bom-display-select')
      .map(item => item.props('modelValue'));

  it('裁剪选了几个部位就一个部位一行，整套的单价不带，工序和部位同名的带出单价', async () => {
    const wrapper = await openCutting(['seat', 'arm', 'bag']);
    expect(partValues(wrapper)).toEqual(['seat', 'arm', 'bag']);
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['', '', '0.03']);
    expect(wrapper.findAll('[data-testid="required-quantity"]').map(item => item.text())).toEqual([
      '100',
      '100',
      '200'
    ]);

    const warning = vi.spyOn(ElMessage, 'warning');
    await submitForm(wrapper);
    expect(warning).toHaveBeenLastCalledWith('椅面、左扶手还没填工价，不做就在“部位”里去掉。');
    expect(api.create).not.toHaveBeenCalled();

    await wrapper.findAll('input[data-testid="wage-unit-price"]')[0]!.setValue('0.08');
    await pickParts(wrapper, ['seat', 'bag']);
    expect(partValues(wrapper)).toEqual(['seat', 'bag']);
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['0.08', '0.03']);
    await submitForm(wrapper);
    expect(api.create.mock.calls[0]![0].lines).toEqual([
      expect.objectContaining({
        bom_line_id: 'seat',
        operation_id: 'operation-1',
        counting_mode: 'SET',
        unit_price: '0.08'
      }),
      expect.objectContaining({ bom_line_id: 'bag', operation_id: 'operation-bag', unit_price: '0.03' })
    ]);
    expect(api.create.mock.calls[0]![0].lines[0]).not.toHaveProperty('wholeSetPrice');
    // 按部位填的价不是整套的价，不能存回方案
    expect(store.save).not.toHaveBeenCalled();
  });

  it('裁剪只做一个部位时，照常带出方案的单价', async () => {
    const wrapper = await openCutting(['seat']);
    expect(partValues(wrapper)).toEqual(['seat']);
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['0.165']);
  });

  it('没选部位不能提交；换了部位，自己填过的留着', async () => {
    const context = componentReportingContext('SEWING');
    context.bom_items.push({ ...context.bom_items[1]!, id: 'sewn-part-2', name: '外袋', label: '外袋' });
    context.operations.push({ ...context.operations[0]!, id: 'operation-2', name: '包边' });
    api.context.mockResolvedValue(context);
    route.query = { schedule_product_id: 'product-a', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = await render();
    const warning = vi.spyOn(ElMessage, 'warning');
    await wrapper.get('[data-testid="choose-operation-scheme"]').trigger('click');
    expect(warning).toHaveBeenLastCalledWith('请先选这次做哪几个部位。');
    await submitForm(wrapper);
    expect(warning).toHaveBeenLastCalledWith('请先选这次做哪几个部位。');

    await pickParts(wrapper, ['sewn-part-1']);
    await pickOperationScheme(wrapper);
    await wrapper.findAll('input[data-testid="wage-unit-price"]')[1]!.setValue('0.2');
    await pickParts(wrapper, ['sewn-part-1', 'sewn-part-2']);
    expect(partValues(wrapper)).toEqual([null, 'sewn-part-1']);
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['', '0.2']);
    await submitForm(wrapper);
    expect(warning).toHaveBeenLastCalledWith('外袋还没填工价，不做就在“部位”里去掉。');
  });

  it('以前按裁片算的裁剪工价，改的时候重新选部位、填单价，原价放在以往工价', async () => {
    route.params = { schemeId: 'old-cut' };
    api.context.mockResolvedValue(componentReportingContext('CUTTING'));
    api.detail.mockResolvedValue({
      data: {
        ...historyScheme(),
        id: 'old-cut',
        status: 'RETURNED',
        remark: '',
        schedule_product_id: 'product-a',
        workshop: { id: 'workshop-1', name: '裁剪车间' },
        crafts: [{ id: 'craft-1', name: '裁剪' }],
        events: [],
        lines: [
          {
            ...historyScheme().lines[0],
            work_item_id: 'old-item',
            operation_id: 'operation-1',
            craft_id: 'craft-1',
            display_name: '椅面裁片-A款',
            counting_mode: 'GROUP',
            cutting_components: [{ component_identity: 'cut-piece-identity', name: '椅面裁片-A款' }],
            previous_price: null,
            declared_price: '0.1650',
            status: 'ACTIVE'
          }
        ]
      },
      etag: '"1"'
    });
    const wrapper = await render();
    expect(
      wrapper.findAllComponents(ElSelect).some(item => item.attributes('data-testid') === 'wage-part-select')
    ).toBe(false);
    expect(partValues(wrapper)).toEqual([null]);
    expect(rowTexts(wrapper, 'wage-unit-price')).toEqual(['']);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="以往工价"]').element.value).toBe('0.165');
    selectByTestId(wrapper, 'bom-display-select').vm.$emit('update:modelValue', 'sewn-part-1');
    selectByTestId(wrapper, 'bom-display-select').vm.$emit('change', 'sewn-part-1');
    await wrapper.get('input[data-testid="wage-unit-price"]').setValue('0.1');
    api.update.mockResolvedValue({ data: { id: 'old-cut' }, etag: '"2"' });
    await submitForm(wrapper);
    const [line] = api.update.mock.calls[0]![1].lines;
    expect(line).toMatchObject({ bom_line_id: 'sewn-part-1', counting_mode: 'SET', unit_price: '0.1' });
    expect(line).not.toHaveProperty('work_item_id');
  });

  it('按当前车间、工艺和所选方案过滤工序', async () => {
    const context = reportingContext(['product-a']);
    context.operations.push({
      id: 'operation-other-product',
      operation_number: 'GX-009',
      product_name: '其他工序品名',
      name: '其他工序',
      craft_id: 'craft-1',
      unit_id: 'unit-1',
      unit_name: '件',
      unit_price: null,
      times_per_product: null
    });
    api.context.mockResolvedValue(context);
    const wrapper = await render();

    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    expect(wrapper.get('[data-testid="choose-operation-scheme"]').text()).toBe('选择或新建方案');
    expect(wrapper.find('[data-testid="operation-product-name-field"]').exists()).toBe(false);
    await pickOperationScheme(wrapper);
    await wrapper.find('[data-testid="add-line"]').trigger('click');
    await nextTick();

    const operationValues = selectByTestId(wrapper, 'wage-operation-select')
      .findAllComponents({ name: 'ElOption' })
      .map(option => option.props('value'));
    expect(operationValues).toEqual(['operation-1']);
  });

  it('金工工艺未绑定计划分类时仍按金工规则提交', async () => {
    const context = metalReportingContext(['product-a']);
    api.context.mockResolvedValue(context);
    api.create.mockResolvedValue({ data: { id: 'scheme-metal' }, etag: '"1"' });
    api.submit.mockResolvedValue({ data: { id: 'scheme-metal' }, etag: '"2"' });
    const wrapper = await render();

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await nextTick();
    expect(selectByTestId(wrapper, 'wage-craft-select').props('modelValue')).toBe('craft-1');
    expect(wrapper.find('[data-testid="choose-operation-scheme"]').exists()).toBe(false);
    await wrapper.find('[data-testid="add-line"]').trigger('click');
    await nextTick();
    selectByTestId(wrapper, 'wage-operation-select').vm.$emit('update:modelValue', 'operation-2');
    const bomSelect = selectByTestId(wrapper, 'metal-bom-display-select');
    bomSelect.vm.$emit('update:modelValue', 'bom-line-1');
    bomSelect.vm.$emit('change', 'bom-line-1');
    declaredPriceInput(wrapper).vm.$emit('update:modelValue', '1.0000');
    await nextTick();
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();

    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        craft_ids: ['craft-1']
      })
    );
    expect(api.create.mock.calls[0][0]).not.toHaveProperty('operation_product_name');
  });

  it('底部提交按钮创建方案后直接使用返回的版本提交审批', async () => {
    api.create.mockResolvedValue({ data: { id: 'scheme-1' }, etag: '"1"' });
    api.submit.mockResolvedValue({ data: { id: 'scheme-1' }, etag: '"2"' });
    const wrapper = await render();

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    selectByTestId(wrapper, 'wage-craft-select').vm.$emit('update:modelValue', 'craft-1');
    await pickOperationScheme(wrapper);

    const operationSelect = selectByTestId(wrapper, 'wage-operation-select');
    operationSelect.vm.$emit('update:modelValue', 'operation-1');
    await nextTick();
    operationSelect.vm.$emit('change', 'operation-1');
    await nextTick();
    await inputByTestId(wrapper, 'wage-production-description-input').setValue('按定位线精准下料');
    await inputByTestId(wrapper, 'wage-line-note-input').setValue('首件确认后批量制作');
    declaredPriceInput(wrapper).vm.$emit('update:modelValue', '1.0000');
    await nextTick();
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();

    expect(api.create).toHaveBeenCalledTimes(1);
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          expect.objectContaining({
            production_description: '按定位线精准下料',
            note: '首件确认后批量制作'
          })
        ]
      })
    );
    expect(api.submit).toHaveBeenCalledWith('scheme-1', '"1"');
  });

  it('提交前阻止科学计数法金额，避免合计与后端保存值不一致', async () => {
    const wrapper = await render();

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    selectByTestId(wrapper, 'wage-craft-select').vm.$emit('update:modelValue', 'craft-1');
    await pickOperationScheme(wrapper);

    const operationSelect = selectByTestId(wrapper, 'wage-operation-select');
    operationSelect.vm.$emit('update:modelValue', 'operation-1');
    await nextTick();
    operationSelect.vm.$emit('change', 'operation-1');
    await nextTick();
    declaredPriceInput(wrapper).vm.$emit('update:modelValue', '1E-1');
    await nextTick();
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();

    expect(api.create).not.toHaveBeenCalled();
    expect(api.submit).not.toHaveBeenCalled();
  });

  it('提交响应丢失时重新读取状态，不重复创建或更新方案', async () => {
    api.create.mockResolvedValue({ data: { id: 'scheme-1' }, etag: '"1"' });
    api.submit.mockRejectedValue({ response: { data: { error: { message: '网络中断' } } } });
    api.detail.mockResolvedValue({ data: { id: 'scheme-1', status: 'PENDING_APPROVAL' }, etag: '"2"' });
    const wrapper = await render();

    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    selectByTestId(wrapper, 'wage-craft-select').vm.$emit('update:modelValue', 'craft-1');
    await pickOperationScheme(wrapper);

    const operationSelect = selectByTestId(wrapper, 'wage-operation-select');
    operationSelect.vm.$emit('update:modelValue', 'operation-1');
    await nextTick();
    operationSelect.vm.$emit('change', 'operation-1');
    await nextTick();
    declaredPriceInput(wrapper).vm.$emit('update:modelValue', '1.0000');
    await nextTick();
    await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
    await flushPromises();

    expect(api.create).toHaveBeenCalledTimes(1);
    expect(api.update).not.toHaveBeenCalled();
    expect(api.detail).toHaveBeenCalledWith('scheme-1');
    expect(router.replace).toHaveBeenCalledWith({ name: 'wage-schemes', query: { detail: 'scheme-1' } });
  });
});

/** 打开一张已有的装配工价 */
async function openSaved(status: string, extra: Record<string, unknown> = {}) {
  route.params = { schemeId: 'scheme-1' };
  const context = reportingContext(['product-a']);
  api.context.mockResolvedValue(context);
  api.detail.mockResolvedValue({
    data: {
      id: 'scheme-1',
      status,
      schedule_product_id: 'product-a',
      workshop: context.workshops[0],
      crafts: context.crafts,
      operation_product_name: '标准工序品名',
      remark: ' 原备注 ',
      task_member_ids: [],
      lines: [
        {
          work_item_id: 'work-1',
          craft_id: 'craft-1',
          operation_id: 'operation-1',
          display_name: '切管',
          counting_mode: 'ORDER',
          production_description: '原说明',
          previous_price: '0.4000',
          revised_price: '0.4500',
          declared_price: '0.5000',
          status: 'ACTIVE',
          note: '',
          bom_component_identity: null
        }
      ],
      ...extra
    },
    etag: '"7"'
  });
  return render();
}

async function submit(wrapper: ReturnType<typeof mount>) {
  await wrapper.findAll('[data-testid="form-actions"] button').at(-1)!.trigger('click');
  await flushPromises();
}

describe('修改和变更已有工价', () => {
  const saved = { data: { id: 'scheme-2' }, etag: '"8"' };

  it('变更已批准的方案：原申报工价转为以往工价，按原版本建立变更并提交审批', async () => {
    api.createChange.mockResolvedValue(saved);
    api.submit.mockResolvedValue(saved);
    const wrapper = await openSaved('APPROVED');
    expect(wrapper.get('h1').text()).toBe('变更工价方案');
    for (const id of ['wage-task-select', 'wage-workshop-select', 'wage-craft-select']) {
      expect(selectByTestId(wrapper, id).props('disabled')).toBe(true);
    }
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0.5');
    await wrapper.get('input[aria-label="单价"]').setValue('0.65');
    await submit(wrapper);
    expect(api.createChange).toHaveBeenCalledExactlyOnceWith(
      'scheme-1',
      {
        product_line_id: 'line-product-a',
        schedule_product_id: 'product-a',
        workshop_id: 'workshop-1',
        craft_ids: ['craft-1'],
        operation_product_name: '标准工序品名',
        remark: '原备注',
        history_source_scheme_id: null,
        lines: [
          {
            work_item_id: 'work-1',
            bom_line_id: null,
            craft_id: 'craft-1',
            operation_id: 'operation-1',
            display_name: '切管',
            counting_mode: 'ORDER',
            production_description: '原说明',
            previous_price: '0.5000',
            revised_price: null,
            declared_price: '0.65',
            unit_price: '0.65',
            times_per_product: 1,
            status: 'ACTIVE',
            note: ''
          }
        ]
      },
      '"7"'
    );
    expect(api.submit).toHaveBeenCalledWith('scheme-2', '"8"');
    expect(router.replace).toHaveBeenCalledWith({ name: 'wage-schemes', query: { detail: 'scheme-2' } });
  });

  it('修改草稿保留原有三种工价，直接更新原方案', async () => {
    api.update.mockResolvedValue(saved);
    api.submit.mockResolvedValue(saved);
    const wrapper = await openSaved('DRAFT');
    expect(wrapper.get('h1').text()).toBe('修改工价申请');
    await submit(wrapper);
    expect(api.createChange).not.toHaveBeenCalled();
    expect(api.update).toHaveBeenCalledExactlyOnceWith(
      'scheme-1',
      expect.objectContaining({
        lines: [
          expect.objectContaining({
            previous_price: '0.4000',
            revised_price: '0.4500',
            unit_price: '0.5',
            times_per_product: 1
          })
        ]
      }),
      '"7"'
    );
  });

  it('保存成功但提交失败时留在本页，再次提交只更新已保存的方案', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    api.createChange.mockResolvedValue(saved);
    api.submit.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(saved);
    api.update.mockResolvedValue({ ...saved, etag: '"10"' });
    const wrapper = await openSaved('APPROVED');
    api.detail.mockResolvedValue({ data: { id: 'scheme-2', status: 'DRAFT' }, etag: '"9"' });
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith(expect.stringContaining('提交审批失败，请修正后重试：'));
    expect(router.replace).not.toHaveBeenCalled();
    await submit(wrapper);
    expect(api.createChange).toHaveBeenCalledTimes(1);
    expect(api.update).toHaveBeenCalledWith('scheme-2', expect.anything(), '"9"');
    expect(api.submit).toHaveBeenLastCalledWith('scheme-2', '"10"');
    expect(router.replace).toHaveBeenCalledTimes(1);
  });

  it('作废的明细照样提交，但不计入工价合计', async () => {
    const wrapper = await openSaved('DRAFT');
    selectByTestId(wrapper, 'wage-line-status').vm.$emit('update:modelValue', 'VOID');
    await nextTick();
    expect(wrapper.get('[data-testid="wage-total"]').text()).toContain('¥0');
    expect(wrapper.get('[data-testid="wage-total"]').text()).not.toContain('¥0.5');
    api.update.mockResolvedValue(saved);
    api.submit.mockResolvedValue(saved);
    await submit(wrapper);
    expect(api.update.mock.calls[0][1].lines).toEqual([expect.objectContaining({ status: 'VOID', unit_price: '0.5' })]);
  });

  it('读取失败时可以重试；没有提交权限时不显示提交', async () => {
    auth.user.is_superuser = false;
    api.context.mockRejectedValueOnce(new Error('offline'));
    const wrapper = await render();
    expect(wrapper.text()).toContain('工价方案加载失败');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '重新加载')!
      .trigger('click');
    await flushPromises();
    expect(wrapper.findAll('[data-testid="form-actions"] button').map(button => button.text())).toEqual(['返回']);
  });
});

describe('提交前检查', () => {
  it('按任务单、车间、方案、明细的顺序提示', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    api.context.mockResolvedValue(reportingContext(['product-a', 'product-b']));
    const wrapper = await render();
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith('请选择生产任务单。');
    productSelect(wrapper).vm.$emit('update:modelValue', 'product-a');
    await flushPromises();
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith('请选择车间。');
    workshopSelect(wrapper).vm.$emit('update:modelValue', 'workshop-1');
    await flushPromises();
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith('请选择工价方案。');
    await pickOperationScheme(wrapper);
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith('至少填写一条工价明细。');
    await wrapper.get('[data-testid="add-line"]').trigger('click');
    await submit(wrapper);
    expect(warning).toHaveBeenLastCalledWith('请补齐工价明细。');
    expect(api.create).not.toHaveBeenCalled();
  });
});
