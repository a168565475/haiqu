import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessage, ElSelect, ElUpload } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import OutboundForm from './index.vue';

const api = vi.hoisted(() => ({ batches: vi.fn(), options: vi.fn(), create: vi.fn() }));
vi.mock('@/api/inventory', () => ({
  fetchOutboundBatches: api.batches,
  fetchInventoryOptions: api.options,
  createFinishedGoodsOutbound: api.create
}));

const scope = { production_task_id: 'task1', warehouse_id: 'w', zone_id: 'z' };
const batches = () =>
  ['藏青', '藏青', '深灰'].map((actual_color, i) => ({
    id: `r${i}`,
    receipt_number: `CPRK-${i}`,
    task_number_snapshot: 'HT26226',
    product_name_snapshot: '扶手椅',
    actual_color,
    location_number: `A1-${i}`,
    unit_name: '张',
    remaining_quantity: [1500, 300, 3200][i],
    quantity_per_box: 4
  }));
let wrapper: VueWrapper;
let router: Router;
const warning = vi.spyOn(ElMessage, 'warning');

async function render(query: Record<string, string> = scope) {
  const page = { template: '<div />' };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/new', component: page },
      { path: '/stock', name: 'finished-goods-inventory', component: page },
      { path: '/outbounds/:outboundId', name: 'finished-goods-outbound-detail', component: page }
    ]
  });
  await router.push({ path: '/new', query });
  vi.spyOn(router, 'push').mockResolvedValue(undefined);
  wrapper = mount(OutboundForm, { attachTo: document.body, global: { plugins: [ElementPlus, router] } });
  await flushPromises();
}
const quantities = () => wrapper.findAll('input[placeholder="填写数量"]');
const boxes = () => wrapper.findAll('input[aria-label$="每箱数量"]');
const submitButton = () => wrapper.get('footer .el-button--primary');
async function submit() {
  await submitButton().trigger('click');
  await flushPromises();
}
async function chooseWorker() {
  wrapper.getComponent(ElSelect).vm.$emit('update:modelValue', 'worker');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  api.batches.mockResolvedValue(batches());
  api.options.mockResolvedValue({ employees: [{ id: 'worker', display_name: '仓管' }] });
  api.create.mockResolvedValue({ id: 'new' });
  warning.mockReturnValue({} as never);
  vi.spyOn(ElMessage, 'success').mockReturnValue({} as never);
});
afterEach(() => {
  wrapper?.unmount();
});

it('整单带出各库位，首格聚焦，回车和下键同列向下，超量拦截，留空的库位不提交', async () => {
  await render();
  expect(api.batches).toHaveBeenCalledExactlyOnceWith(scope);
  const inputs = quantities();
  expect(inputs).toHaveLength(3);
  expect(document.activeElement).toBe(inputs[0].element);
  expect(submitButton().attributes('disabled')).toBeDefined();
  await inputs[0].setValue('500');
  await inputs[0].trigger('keydown', { key: 'Enter' });
  expect(document.activeElement).toBe(inputs[1].element);
  await inputs[1].trigger('keydown', { key: 'ArrowDown' });
  expect(document.activeElement).toBe(inputs[2].element);
  await inputs[2].setValue('3201');
  expect(submitButton().attributes('disabled')).toBeDefined();
  expect(wrapper.findAll('input[aria-invalid="true"]')).toHaveLength(1);
  expect(inputs[2].attributes('aria-description')).toBe('最多可出库 3,200 张');
  await submit();
  expect(api.create).not.toHaveBeenCalled();
  await inputs[2].setValue('800');
  await chooseWorker();
  await submit();
  expect(api.create).toHaveBeenCalledExactlyOnceWith(
    {
      client_request_id: expect.stringMatching(/^[\da-f-]{36}$/),
      responsible_employee_id: 'worker',
      shipment_date: new Date().toLocaleDateString('sv-SE'),
      loading_fee: 0,
      other_fee: 0,
      remark: '',
      items: [
        { receipt_id: 'r0', expected_remaining_quantity: 1500, outbound_quantity: 500, quantity_per_box: 4 },
        { receipt_id: 'r2', expected_remaining_quantity: 3200, outbound_quantity: 800, quantity_per_box: 4 }
      ]
    },
    []
  );
  expect(router.push).toHaveBeenCalledExactlyOnceWith({
    name: 'finished-goods-outbound-detail',
    params: { outboundId: 'new' }
  });
  // 已生成的单据不能再点一次
  expect(submitButton().attributes('disabled')).toBeDefined();
});

it('每箱数量只校验本次出库的行，错误可清零修正', async () => {
  await render();
  await boxes()[0].setValue('0');
  await quantities()[1].setValue('2');
  expect(submitButton().attributes('disabled')).toBeUndefined();
  await quantities()[0].setValue('1');
  expect(submitButton().attributes('disabled')).toBeDefined();
  await wrapper.get('tbody tr:first-child button').trigger('click');
  expect(submitButton().attributes('disabled')).toBeUndefined();
  expect(wrapper.findAll('tbody tr')).toHaveLength(3);
});

it('按勾选的入库批次读取，没有来源时说明并给出返回入口', async () => {
  await render({ receipt_ids: 'r1, r2,' });
  expect(api.batches).toHaveBeenCalledExactlyOnceWith(['r1', 'r2']);
  wrapper.unmount();
  api.batches.mockClear();
  await render({});
  expect(api.batches).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('没有可出库的库存批次，请从库存汇总选择记录。');
  await wrapper
    .findAll('button')
    .find(button => button.text() === '返回成品汇总')!
    .trigger('click');
  expect(router.push).toHaveBeenCalledWith({ name: 'finished-goods-inventory', query: { tab: 'stock' } });
});

it('依次提示缺负责人、跨任务和图片不合要求，不提交', async () => {
  const data = batches();
  data[2].task_number_snapshot = 'HT-OTHER';
  api.batches.mockResolvedValue(data);
  await render();
  await quantities()[0].setValue('1');
  await quantities()[2].setValue('1');
  await submit();
  expect(warning).toHaveBeenLastCalledWith('请选择出库负责人。');
  await chooseWorker();
  await submit();
  expect(warning).toHaveBeenLastCalledWith('一张出货单只能包含同一生产任务单或同一原单号的库存。');
  await quantities()[2].setValue('');
  const document = new File(['x'], '装卸.pdf');
  const upload = wrapper.getComponent(ElUpload).props('onChange') as (file: unknown, files: unknown[]) => void;
  upload({}, [{ raw: document }]);
  await submit();
  expect(warning).toHaveBeenLastCalledWith('最多上传 20 张 JPG、PNG、GIF 或 WebP 图片，单张不能超过 5MB。');
  expect(api.create).not.toHaveBeenCalled();
  const image = new File(['x'], '装卸.jpg');
  upload({}, [{ raw: image }]);
  await submit();
  expect(api.create).toHaveBeenCalledExactlyOnceWith(expect.any(Object), [image]);
});

it('一次超过 100 个入库批次时要求分单', async () => {
  const [batch] = batches();
  api.batches.mockResolvedValue(Array.from({ length: 101 }, (_, index) => ({ ...batch, id: `r${index}` })));
  await render();
  for (const input of quantities()) (input.element as HTMLInputElement).value = '1';
  await Promise.all(quantities().map(input => input.trigger('input')));
  await chooseWorker();
  await submit();
  expect(warning).toHaveBeenLastCalledWith('每张出货单最多填写 100 个入库批次，请分单出库。');
  expect(api.create).not.toHaveBeenCalled();
});

it('提交失败时留在本页，保留已填数量并说明原因，可以再次提交', async () => {
  const failure = new AxiosError('conflict');
  failure.response = { status: 409, data: { error: { message: '库存已变化，请重新核对。' } } } as never;
  api.create.mockRejectedValueOnce(failure);
  await render();
  await quantities()[0].setValue('5');
  await chooseWorker();
  await submit();
  expect(wrapper.text()).toContain('库存已变化，请重新核对。');
  expect(router.push).not.toHaveBeenCalled();
  expect((quantities()[0].element as HTMLInputElement).value).toBe('5');
  await submit();
  expect(api.create).toHaveBeenCalledTimes(2);
  expect(router.push).toHaveBeenCalledOnce();
});

it('没收到出库结果时提示直接再点一次，两次提交用同一个编号', async () => {
  api.create.mockRejectedValueOnce(new AxiosError('timeout'));
  await render();
  await quantities()[0].setValue('5');
  await chooseWorker();
  await submit();
  expect(wrapper.text()).toContain('可能已经出库');
  await submit();
  const [first, second] = api.create.mock.calls.map(([payload]) => payload);
  expect(second).toEqual(first);
  expect(first.client_request_id).toBeTruthy();
  expect(router.push).toHaveBeenCalledOnce();
});
