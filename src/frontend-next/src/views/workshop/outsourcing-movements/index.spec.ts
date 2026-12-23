import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchOutsourcingMovements } from '@/api/outsourcingMovements';
import { button, mountListPage } from '@/test/list-page';
import type { OutsourcingMovementRow } from '@/types/outsourcingMovements';
import OutsourcingMovements from './index.vue';

vi.mock('@/api/outsourcingMovements', () => ({ fetchOutsourcingMovements: vi.fn() }));
const api = vi.mocked(fetchOutsourcingMovements);

const row = (overrides: Partial<OutsourcingMovementRow> = {}): OutsourcingMovementRow => ({
  id: 'move-1',
  task_number: 'SC-1',
  business_date: '2026-11-02',
  process: 'SEWING',
  factory_name: '示例加工点',
  item_name: '椅面',
  quantity: '1200.0000',
  unit: '套',
  order_number: 'WF-1',
  voucher_number: 'FH-1',
  direct_transfer: false,
  products: [],
  ...overrides
});

let wrapper: VueWrapper;
async function open(url = '/list') {
  wrapper = (await mountListPage(OutsourcingMovements, url, [])).wrapper;
}
const lastQuery = () => api.mock.lastCall![0];
const body = () => wrapper.get('.el-table__body').text();

beforeEach(() => {
  vi.clearAllMocks();
  api.mockResolvedValue({ data: [row()], meta: { total: 120, page: 1, page_size: 50, total_pages: 3 } } as never);
});
afterEach(() => wrapper.unmount());

describe('外协收发', () => {
  it('默认读取外协发出的全部工序，显示单号、凭证和数量', async () => {
    await open();
    expect(lastQuery()).toEqual({ task_number: '', direction: 'dispatch', process: '', page: 1, page_size: 50 });
    expect(wrapper.get('thead').text()).toContain('发出日期');
    for (const text of ['SC-1', '2026-11-02', 'WF-1', 'FH-1', '车缝', '示例加工点', '椅面', '1,200 套']) {
      expect(body()).toContain(text);
    }
    expect(body()).not.toContain('丝印点直送');
  });

  it('直送和共用颜色单独标明', async () => {
    api.mockResolvedValue({
      data: [row({ direct_transfer: true, shared_color: '黑色', process: 'SCREEN_PRINTING' })],
      meta: { total: 1, total_pages: 1 }
    } as never);
    await open();
    expect(body()).toContain('丝印点直送');
    expect(body()).toContain('共用 · 黑色');
    expect(body()).toContain('丝印');
  });

  it('切换到入库立即查询第一页，不带上还没查询的输入；重置不离开当前页签', async () => {
    await open('/list?task_number=SC-1&page=2');
    expect(lastQuery()).toMatchObject({ task_number: 'SC-1', page: 2 });
    await wrapper.get('input[aria-label="生产任务单号"]').setValue('未查询');
    await wrapper.get('input[value="receipt"]').setValue(true);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ direction: 'receipt', task_number: 'SC-1', page: 1 });
    expect(wrapper.get('thead').text()).toContain('入库日期');
    expect(api.mock.calls[0][1].aborted).toBe(true);
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ direction: 'receipt', task_number: '', process: '' });
  });

  it('选择工序立即查询', async () => {
    await open();
    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'SCREEN_PRINTING');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ process: 'SCREEN_PRINTING', page: 1 });
  });

  it('读取失败显示原因并可重试', async () => {
    api.mockRejectedValueOnce(new Error('offline'));
    await open();
    expect(wrapper.text()).toContain('查询外协收发失败，请稍后重试。');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(body()).toContain('SC-1');
  });
});
