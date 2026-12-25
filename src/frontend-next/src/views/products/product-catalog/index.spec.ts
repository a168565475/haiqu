import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { ElAutocomplete, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ProductCatalog } from '@/types/productCatalog';
import ProductCatalogPage from './index.vue';

const auth = vi.hoisted(() => ({ permissions: new Set<string>() }));
const confirm = vi.hoisted(() => vi.fn());
const prompt = vi.hoisted(() => vi.fn());
const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (key: string) => auth.permissions.has(key) })
}));
vi.mock('element-plus', async original => ({
  ...(await original<object>()),
  ElMessageBox: { confirm, prompt },
  ElMessage: message
}));
const api = vi.hoisted(() => ({
  fetchProductCatalogs: vi.fn(),
  fetchProductCatalogOptions: vi.fn(),
  fetchProductCatalogNames: vi.fn(),
  fetchProductCatalogEditor: vi.fn(),
  createProductCatalogEditor: vi.fn(),
  saveProductCatalogEditor: vi.fn(),
  deleteProductCatalogName: vi.fn(),
  createProductCatalogCategory: vi.fn(),
  fetchProductCatalogCategory: vi.fn(),
  renameProductCatalogCategory: vi.fn(),
  deleteProductCatalogCategory: vi.fn()
}));
vi.mock('@/api/productCatalog', async original => ({ ...(await original<object>()), ...api }));

const group = (id = 'n1', text = '桌子', count = 1) => ({
  id,
  name: text,
  category_id: 'cat1',
  category_name: '家具',
  product_count: count,
  updated_at: '2026-12-01'
});
const product = (id = 'p1', change: Partial<ProductCatalog> = {}): ProductCatalog => ({
  id,
  name_id: 'n1',
  name: '桌子',
  category_id: 'cat1',
  category_name: '家具',
  product_code: 'P001',
  item_number: 'H001',
  specification: '120×80',
  unit: '套',
  scale: '常规',
  colors: [{ id: 'color1', value: '白色' }],
  materials: [],
  thicknesses: [],
  updated_at: '2026-12-01',
  ...change
});
const editor = (products = [product()], etag = '"v1"') => ({
  data: { name: group('n1', '桌子', products.length), products },
  etag
});
const page = (data: ProductCatalog[]) => ({
  data,
  meta: { page: 1, page_size: 50, total: data.length, total_pages: 1 }
});

let wrapper: VueWrapper;
async function setup() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/product-catalog', component: ProductCatalogPage }]
  });
  await router.push('/product-catalog');
  wrapper = mount(ProductCatalogPage, { attachTo: document.body, global: { plugins: [router] } });
  await flushPromises();
}
const body = () => document.body;
const button = (text: string) =>
  [...body().querySelectorAll<HTMLButtonElement>('button')].filter(item => item.textContent?.trim() === text).at(-1);
async function click(text: string) {
  button(text)!.click();
  await flushPromises();
}
const formItem = (label: string) =>
  [...body().querySelectorAll('.el-form-item')].find(
    item => item.querySelector('.el-form-item__label')?.textContent === label
  )!;
async function fill(label: string, value: string) {
  const input = formItem(label).querySelector('input')!;
  input.value = value;
  input.dispatchEvent(new Event('input'));
  await flushPromises();
}
async function chooseCategory(value: string) {
  wrapper
    .findAllComponents(ElSelect)
    .find(item => item.props('placeholder') === '请选择主品类')!
    .vm.$emit('update:modelValue', value);
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  confirm.mockResolvedValue('confirm');
  auth.permissions = new Set(['view', 'add', 'change'].map(action => `product_catalog.${action}_productcatalog`));
  api.fetchProductCatalogs.mockResolvedValue(page([product()]));
  api.fetchProductCatalogOptions.mockResolvedValue({
    categories: [
      { id: 'cat1', name: '家具', name_count: 1 },
      { id: 'cat2', name: '配件', name_count: 0 }
    ],
    units: ['套', '件'],
    scales: ['常规', '定制']
  });
  api.fetchProductCatalogNames.mockResolvedValue([group()]);
  api.fetchProductCatalogEditor.mockResolvedValue(editor());
  api.saveProductCatalogEditor.mockResolvedValue(editor());
  api.createProductCatalogEditor.mockResolvedValue(editor());
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = '';
});

describe('产品总表', () => {
  const lines = () => wrapper.findAll('td.tree-cell').map(cell => cell.text().replace(/\s+/g, ''));
  const many = () => [
    product('p1'),
    product('p2', { item_number: 'H002' }),
    product('p3', { name_id: 'n2', name: '餐桌', item_number: 'H003' }),
    product('p4', { name_id: 'n3', name: '桌布', category_id: 'cat2', category_name: '配件', item_number: '' })
  ];

  it('主品类下面挂品名，品名下面挂产品；只有一个产品的品名写在一行', async () => {
    api.fetchProductCatalogs.mockResolvedValue(page(many()));
    await setup();
    expect(lines()).toEqual([
      '家具2个品名，3个产品',
      '桌子2个产品',
      'H001',
      'H002',
      '餐桌H003',
      '配件1个品名，1个产品',
      '桌布'
    ]);
    // 每个产品一组操作按钮，主品类和有多个产品的品名没有
    expect([...body().querySelectorAll('[data-action="edit"]')]).toHaveLength(4);
    // 竖线到最后一个下级为止；桌子后面还有餐桌，它的产品旁边要让主品类的线穿过去
    const branches = wrapper.findAll('td.tree-cell').map(cell => ({
      last: cell.find('.is-last').exists(),
      passing: cell.find('.is-passing').exists()
    }));
    expect(branches.map(item => item.last)).toEqual([false, false, false, true, true, false, true]);
    expect(branches.map(item => item.passing)).toEqual([false, false, true, true, false, false, false]);
  });

  it('可以单独收起、全部收起；换查询条件后全部展开', async () => {
    api.fetchProductCatalogs.mockResolvedValue(page(many()));
    await setup();
    await wrapper.findAll('td.tree-cell button')[1]!.trigger('click');
    expect(lines()).toEqual(['家具2个品名，3个产品', '桌子2个产品', '餐桌H003', '配件1个品名，1个产品', '桌布']);
    await click('全部收起');
    expect(lines()).toEqual(['家具2个品名，3个产品', '配件1个品名，1个产品']);
    await wrapper.get('[aria-label="搜索产品"]').setValue('H00');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(lines()).toHaveLength(7);
    expect(button('全部收起')).toBeDefined();
  });

  it('产品超过一批时接着读完，不分页，主品类不会被切成两半', async () => {
    api.fetchProductCatalogs.mockImplementation(async ({ page: number }: { page: number }) => ({
      data: [product(`p${number}`, { item_number: `H00${number}` })],
      meta: { page: number, page_size: 100, total: 3, total_pages: 3 }
    }));
    await setup();
    expect(api.fetchProductCatalogs).toHaveBeenCalledTimes(3);
    expect(lines()).toEqual(['家具1个品名，3个产品', '桌子3个产品', 'H001', 'H002', 'H003']);
    expect(wrapper.find('.el-pagination').exists()).toBe(false);
  });

  it('进来就列出全部品类的产品，关键词和主品类一起查', async () => {
    await setup();
    expect(api.fetchProductCatalogs).toHaveBeenCalledWith({
      q: undefined,
      category_id: undefined,
      page: 1,
      page_size: 100
    });
    expect(wrapper.text()).toContain('桌子');
    expect(wrapper.text()).toContain('白色');
    await wrapper.get('[aria-label="搜索产品"]').setValue('H001');
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.props('placeholder') === '主品类：全部')!
      .vm.$emit('update:modelValue', 'cat1');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(api.fetchProductCatalogs).toHaveBeenLastCalledWith({
      q: 'H001',
      category_id: 'cat1',
      page: 1,
      page_size: 100
    });
  });

  it('无查看权限不读取；只有查看权限时只能看', async () => {
    auth.permissions = new Set();
    await setup();
    expect(api.fetchProductCatalogs).not.toHaveBeenCalled();
    wrapper.unmount();
    auth.permissions = new Set(['product_catalog.view_productcatalog']);
    await setup();
    expect(button('新增产品')).toBeUndefined();
    expect(button('删除')).toBeUndefined();
    await click('查看');
    expect(formItem('规格').querySelector('input')!.disabled).toBe(true);
    expect(button('保存')).toBeUndefined();
  });
});

describe('编辑产品', () => {
  it('改一条只提交这一条，带上读到的版本，保存后留在当前列表', async () => {
    api.fetchProductCatalogEditor.mockResolvedValue(editor([product(), product('p2')]));
    await setup();
    await click('编辑');
    expect(formItem('品名').textContent).toContain('2 条产品，改名会一起改');
    await fill('规格', '140×80');
    await click('保存');
    expect(api.saveProductCatalogEditor).toHaveBeenCalledWith(
      'n1',
      {
        name: '桌子',
        products: [
          {
            id: 'p1',
            product_code: 'P001',
            item_number: 'H001',
            specification: '140×80',
            unit: '套',
            scale: '常规',
            colors: ['白色'],
            materials: [],
            thicknesses: []
          }
        ],
        delete_product_ids: []
      },
      '"v1"'
    );
    expect(api.fetchProductCatalogs).toHaveBeenCalledTimes(2);
  });

  it('别人先改过时不保存，输入保留，可以重新读取', async () => {
    await setup();
    await click('编辑');
    await fill('规格', '我的修改');
    api.saveProductCatalogEditor.mockRejectedValueOnce({ response: { status: 412 } });
    await click('保存');
    expect(body().textContent).toContain('数据已被其他人更新，本次未保存。');
    expect(formItem('规格').querySelector('input')!.value).toBe('我的修改');
    api.fetchProductCatalogEditor.mockResolvedValue(editor([product('p1', { specification: '别人的' })], '"v2"'));
    await click('重新读取最新资料');
    expect(formItem('规格').querySelector('input')!.value).toBe('别人的');
  });

  it('停用的旧单位没改就能保存；颜色留空框会提示', async () => {
    api.fetchProductCatalogEditor.mockResolvedValue(editor([product('p1', { unit: '旧单位' })]));
    await setup();
    await click('编辑');
    (formItem('颜色').querySelector('[aria-label="添加颜色"]') as HTMLButtonElement).click();
    await flushPromises();
    await click('保存');
    // 表单提示延迟 100 毫秒才显示
    await vi.waitFor(() => expect(formItem('颜色').textContent).toContain('请填写或删除空的颜色输入框'));
    expect(api.saveProductCatalogEditor).not.toHaveBeenCalled();
    (formItem('颜色').querySelector('[aria-label="删除颜色2"]') as HTMLButtonElement).click();
    await flushPromises();
    await click('保存');
    expect(api.saveProductCatalogEditor.mock.calls[0]![1].products[0].unit).toBe('旧单位');
  });
});

describe('新增产品', () => {
  async function openCreate(name: string) {
    await setup();
    await click('新增产品');
    await chooseCategory('cat1');
    wrapper.getComponent(ElAutocomplete).vm.$emit('update:modelValue', name);
    await flushPromises();
    await fill('规格', '60×60');
  }

  it('已有品名就加进去，不会建出两个同名品名', async () => {
    await openCreate(' 桌子 ');
    await click('保存');
    expect(api.createProductCatalogEditor).not.toHaveBeenCalled();
    expect(api.saveProductCatalogEditor).toHaveBeenCalledWith(
      'n1',
      expect.objectContaining({ name: '桌子', products: [expect.objectContaining({ specification: '60×60' })] }),
      '"v1"'
    );
  });

  it('新品名连同产品一起建', async () => {
    await openCreate('椅子');
    await click('保存');
    expect(api.createProductCatalogEditor).toHaveBeenCalledWith({
      category_id: 'cat1',
      name: '椅子',
      products: [expect.objectContaining({ specification: '60×60' })]
    });
    // 新产品排在自己的主品类里，列表切过去才看得到
    expect(api.fetchProductCatalogs).toHaveBeenLastCalledWith({
      q: undefined,
      category_id: 'cat1',
      page: 1,
      page_size: 100
    });
  });

  it('没填主品类、品名或产品资料时说明缺什么', async () => {
    await setup();
    await click('新增产品');
    await click('保存');
    await vi.waitFor(() => expect(formItem('品名').textContent).toContain('请输入品名'));
    expect(formItem('主品类').querySelector('.el-form-item__error')!.textContent).toContain('请选择主品类');
    await chooseCategory('cat1');
    wrapper.getComponent(ElAutocomplete).vm.$emit('update:modelValue', '椅子');
    await flushPromises();
    await click('保存');
    await vi.waitFor(() => expect(formItem('规格').textContent).toContain('至少填一项'));
    expect(api.createProductCatalogEditor).not.toHaveBeenCalled();
  });
});

describe('删除产品', () => {
  it('品名下还有别的产品时只删这一条', async () => {
    api.fetchProductCatalogEditor.mockResolvedValue(editor([product(), product('p2')]));
    await setup();
    await click('删除');
    expect(api.saveProductCatalogEditor).toHaveBeenCalledWith(
      'n1',
      { name: '桌子', products: [], delete_product_ids: ['p1'] },
      '"v1"'
    );
    expect(api.deleteProductCatalogName).not.toHaveBeenCalled();
  });

  it('只剩这一条时先说明，再连品名一起删；取消不删', async () => {
    confirm.mockRejectedValueOnce('cancel');
    await setup();
    await click('删除');
    expect(confirm.mock.calls[0]![0]).toContain('品名会一起删除');
    expect(api.deleteProductCatalogName).not.toHaveBeenCalled();
    await click('删除');
    expect(api.deleteProductCatalogName).toHaveBeenCalledWith('n1', '"v1"');
  });

  it('被单据使用时说明原因，列表不变', async () => {
    api.deleteProductCatalogName.mockRejectedValueOnce({
      response: { data: { error: { field_errors: { detail: ['BOM单据正在使用该选项，不能删除。'] } } } }
    });
    await setup();
    await click('删除');
    expect(message.error).toHaveBeenCalledWith('BOM单据正在使用该选项，不能删除。');
    expect(wrapper.text()).toContain('桌子');
  });
});

describe('维护主品类', () => {
  it('新增、改名都读最新版本；有品名的不能删；空品名可以清掉', async () => {
    api.fetchProductCatalogNames.mockResolvedValue([group(), group('n9', '空品名', 0)]);
    api.fetchProductCatalogEditor.mockResolvedValue({
      data: { name: group('n9', '空品名', 0), products: [] },
      etag: '"e"'
    });
    await setup();
    await click('维护主品类');
    const rows = [...body().querySelectorAll('.el-table__row')].filter(row =>
      row.querySelector('[data-action="rename"]')
    );
    expect(rows[0]!.querySelector<HTMLButtonElement>('[data-action="delete"]')!.disabled).toBe(true);
    expect(rows[1]!.querySelector<HTMLButtonElement>('[data-action="delete"]')!.disabled).toBe(false);
    prompt.mockResolvedValueOnce({ value: ' 行军床 ' }).mockResolvedValueOnce({ value: '桌椅' });
    await click('新增主品类');
    expect(api.createProductCatalogCategory).toHaveBeenCalledWith('行军床');
    api.fetchProductCatalogCategory.mockResolvedValue({
      data: { id: 'cat1', name: '家具', name_count: 1 },
      etag: '"c1"'
    });
    rows[0]!.querySelector<HTMLButtonElement>('[data-action="rename"]')!.click();
    await flushPromises();
    expect(api.renameProductCatalogCategory).toHaveBeenCalledWith('cat1', '桌椅', '"c1"');
    body().querySelector<HTMLElement>('[aria-label="没有产品的品名"] .el-tag__close')!.click();
    await flushPromises();
    expect(api.deleteProductCatalogName).toHaveBeenCalledWith('n9', '"e"');
  });
});
