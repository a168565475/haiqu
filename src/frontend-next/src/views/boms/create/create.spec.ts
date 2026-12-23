import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElRadioButton } from 'element-plus';
import { afterEach, expect, it, vi } from 'vitest';
import BomCreate from './index.vue';

const api = vi.hoisted(() => ({ fetchBomOptions: vi.fn(), fetchBoms: vi.fn(), createBom: vi.fn() }));
const query = vi.hoisted(() => ({
  method: 'COPY' as string | undefined,
  production_task_product_id: 'target-navy' as string | undefined
}));
vi.mock('@/api/boms', () => api);
vi.mock('vue-router', () => ({ useRoute: () => ({ query }), useRouter: () => ({ push: vi.fn() }) }));

const black = {
  id: 'source-black',
  bom_number: 'BOM004',
  production_task_number: 'QA-COPY-01',
  product_catalog_id: 'bed',
  product_name_snapshot: '测试产品A',
  product_color_snapshot: '黑色',
  product_unit_name: '把',
  order_quantity: '400.0000',
  source_quantity: '380',
  status: 'VERIFIED',
  status_display: '已确认',
  version_number: 1,
  section_count: 2,
  line_count: 8
};
const navy = {
  ...black,
  id: 'source-navy',
  bom_number: 'BOM005',
  product_color_snapshot: '藏青',
  order_quantity: '700.0000',
  status: 'PENDING_CONFIRMATION',
  status_display: '待确认'
};
const target = {
  id: 'target-navy',
  product_catalog_id: 'bed' as string | null,
  task_number: 'QA-COPY-01',
  task_etag: 'task-etag',
  product_name: '测试产品A',
  product_code: 'BED',
  order_quantity: '700',
  batch_quantity: null as string | null,
  existing_bom_count: 0
};
let page: VueWrapper;

async function open(products: object[] = [target], history: object[] = [black, navy]) {
  api.fetchBomOptions.mockResolvedValue({ production_task_products: structuredClone(products), history_boms: history });
  api.createBom.mockResolvedValue({ id: 'created-bom', bom_number: 'BOM006' });
  page = mount(BomCreate, { global: { plugins: [ElementPlus], stubs: { teleport: true } } });
  await flushPromises();
}
const createButton = () => page.findAll('button').find(item => item.text() === '创建 BOM 草稿')!;
const rows = (table: string) => page.get(table).findAll('.el-table__body tbody tr');
const dialog = () => page.find('[data-testid="create-dialog"]');
const summary = () => page.get('[data-testid="copy-summary"]').text();

afterEach(() => {
  page?.unmount();
  query.method = 'COPY';
  query.production_task_product_id = 'target-navy';
  vi.clearAllMocks();
});

it.each([undefined, 'IMPORT'])('入口参数 %s 默认空白新建，带着产品进来直接打开弹窗，可立即创建', async method => {
  query.method = method;
  await open();
  expect(page.findAllComponents(ElRadioButton).map(item => item.text())).toEqual(['空白新建', '复制历史 BOM']);
  expect(page.find('input[type="file"]').exists()).toBe(false);
  expect(page.text()).not.toMatch(/Excel|上传|分款方案|下一步|检查并创建/);
  await createButton().trigger('click');
  await flushPromises();
  expect(api.createBom).toHaveBeenCalledWith(expect.objectContaining({ creationMethod: 'BLANK' }));
  expect(api.createBom.mock.calls[0]![0].sourceBomId).toBeUndefined();
  // 页签保留时回到本页：弹窗已关，建过的产品不再出现
  expect(page.get('.app-window-overlay').isVisible()).toBe(false);
  expect(rows('.task-table')).toHaveLength(0);
});

it('任务表把名称和颜色分列、不显示客户，选中后在弹窗里创建，取消后可换一个产品', async () => {
  query.method = undefined;
  query.production_task_product_id = undefined;
  const product = { ...target, order_quantity: '2000.0000', unit_name: '套', task_status: 'READY' };
  await open([
    { ...product, id: 'task-black', color_name: '黑色' },
    { ...product, id: 'task-navy', color_name: '藏青色', customer_name: '虚构客户' }
  ]);
  const headers = page.findAll('.task-table thead th').map(item => item.text());
  expect(headers).toEqual(['生产任务单', '产品名称', '颜色', '生产数量', '任务状态', '操作']);
  const choices = rows('.task-table');
  expect(choices[1]!.findAll('td')[1]!.text()).toBe('测试产品ABED');
  expect(choices[1]!.findAll('td')[2]!.text()).toBe('藏青色');
  expect(choices[1]!.text()).toMatch(/2,000 套.*已接单/);
  expect(dialog().exists()).toBe(false);

  await choices[1]!.trigger('click');
  await flushPromises();
  expect(rows('.task-table')).toHaveLength(2);
  expect(dialog().text()).toMatch(/产品名称测试产品A.*颜色藏青色/);
  expect(page.text()).not.toContain('虚构客户');

  await page
    .findAll('button')
    .find(item => item.text() === '取消')!
    .trigger('click');
  await rows('.task-table')[0]!.trigger('click');
  await flushPromises();
  expect(dialog().text()).toContain('黑色');
  await createButton().trigger('click');
  expect(api.createBom).toHaveBeenCalledWith(expect.objectContaining({ productionTaskProductId: 'task-black' }));
});

it('换产品时清空上一次选的历史 BOM、搜索词和数量说明', async () => {
  await open([
    { ...target, batch_quantity: '650' },
    { ...target, id: 'target-other', batch_quantity: '650' }
  ]);
  await rows('.history-table')[0]!.trigger('click');
  await page.get('input[aria-label="数量差异说明"]').setValue('上一次的说明');
  await page
    .findAll('button')
    .find(item => item.text() === '取消')!
    .trigger('click');
  await rows('.task-table')[1]!.trigger('click');
  await flushPromises();
  expect(page.find('[data-testid="copy-summary"]').exists()).toBe(false);
  expect(page.get<HTMLInputElement>('input[aria-label="数量差异说明"]').element.value).toBe('');
  expect(createButton().attributes('disabled')).toBeDefined();
});

it('用任务单、颜色数量和状态区分历史 BOM，选中后说明按哪个数量创建', async () => {
  await open();
  const choices = rows('.history-table');
  expect(choices[0]!.text()).toMatch(/QA-COPY-01.*黑色.*400 把.*已确认/);
  expect(choices[1]!.text()).toMatch(/QA-COPY-01.*藏青.*700 把.*待确认/);
  expect(createButton().attributes('disabled')).toBeDefined();
  await choices[0]!.trigger('click');
  expect(summary()).toContain('QA-COPY-01 · 测试产品A · 黑色 · 400 把 · 已确认');
  expect(summary()).toContain('2 个用料分类、8 行明细');
  expect(summary()).toContain('历史 BOM 为 400 把，本次按 700');
  await createButton().trigger('click');
  expect(api.createBom).toHaveBeenCalledWith(
    expect.objectContaining({
      productionTaskProductId: 'target-navy',
      creationMethod: 'COPY',
      sourceBomId: black.id,
      quantityDifferenceReason: ''
    })
  );
});

it('任务、产品、数量和状态都相同时才在说明里加版本', async () => {
  await open([target], [black, { ...black, id: 'source-black-v2', version_number: 2 }, navy]);
  await rows('.history-table')[1]!.trigger('click');
  expect(summary()).toContain('400 把 · V2 · 已确认');
  await rows('.history-table')[2]!.trigger('click');
  expect(summary()).toContain('700 把 · 待确认');
});

it('切回空白新建后不再带历史 BOM', async () => {
  await open();
  await rows('.history-table')[0]!.trigger('click');
  await page.get('input[value="BLANK"]').setValue(true);
  await createButton().trigger('click');
  const payload = api.createBom.mock.calls[0]![0];
  expect(payload.creationMethod).toBe('BLANK');
  expect(payload.sourceBomId).toBeUndefined();
});

it('批次数量与本次不一致时才出现数量说明，填写后才能创建', async () => {
  await open([{ ...target, batch_quantity: '650' }]);
  await rows('.history-table')[0]!.trigger('click');
  expect(page.text()).toMatch(/生产批次合计 650.*少 50/);
  expect(createButton().attributes('disabled')).toBeDefined();
  await page.get('input[aria-label="数量差异说明"]').setValue('本次按任务 700 把执行');
  expect(createButton().attributes('disabled')).toBeUndefined();
  await createButton().trigger('click');
  expect(api.createBom).toHaveBeenCalledWith(
    expect.objectContaining({ quantityDifferenceReason: '本次按任务 700 把执行' })
  );
});

it('未关联产品也能搜索较早的不同产品 BOM 并复制', async () => {
  const olderBom = {
    ...black,
    id: 'older-bom',
    production_task_number: 'QA-OLD-182',
    product_catalog_id: 'chair',
    product_name_snapshot: '旧款椅'
  };
  api.fetchBoms.mockResolvedValue({ data: [olderBom], meta: { total: 1 } });
  await open([{ ...target, product_catalog_id: null }], [black]);
  expect(rows('.history-table')).toHaveLength(1);
  await page.get('input[aria-label="搜索历史 BOM"]').setValue('qa-old');
  await vi.waitFor(() => expect(api.fetchBoms).toHaveBeenCalledWith(expect.objectContaining({ q: 'qa-old' })));
  await flushPromises();
  await rows('.history-table')[0]!.trigger('click');
  expect(summary()).toContain('QA-OLD-182 · 旧款椅');
  await createButton().trigger('click');
  expect(api.createBom).toHaveBeenCalledWith(expect.objectContaining({ sourceBomId: olderBom.id }));
});
