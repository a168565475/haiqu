import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPowderCoatingMovements } from '@/api/powderCoating';
import { button } from '@/test/list-page';
import type { PowderCoatingRow } from '@/types/powderCoating';
import PowderCoating from './index.vue';

vi.mock('@/api/powderCoating', () => ({ fetchPowderCoatingMovements: vi.fn() }));
const api = vi.mocked(fetchPowderCoatingMovements);

const row: PowderCoatingRow = {
  id: 'coat-1',
  task_number: 'SC-1',
  factory_name: '示例喷塑厂',
  part_name: '前脚管',
  specification: '',
  spray_color: '哑光黑',
  order_id: 'order-1',
  business_date: '2026-11-02',
  quantity: '300.0000',
  unit: '支',
  source: 'TUBE',
  voucher_number: 'PS-1',
  expected_return_date: '2026-11-08',
  reminder: { status: 'OVERDUE', label: '逾期 2 天' },
  products: []
};

let wrapper: VueWrapper;
async function open(url = '/list') {
  const blank = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/list', component: blank },
      { path: '/tube/:id', name: 'workshop-outsourcing-tube-detail', component: blank }
    ]
  });
  await router.push(url);
  wrapper = mount(PowderCoating, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}
const lastQuery = () => api.mock.lastCall![0];
const body = () => wrapper.get('.el-table__body').text();

beforeEach(() => {
  vi.clearAllMocks();
  api.mockResolvedValue({ data: [row], meta: { total: 1, page: 1, page_size: 50, total_pages: 1 } } as never);
});
afterEach(() => wrapper.unmount());

describe('喷塑收发', () => {
  it('默认读取喷塑发出，显示交期、约定回厂日，凭证号在新标签页打开原外发单', async () => {
    await open();
    expect(lastQuery()).toEqual({
      task_number: '',
      follow_up: 'ALL',
      owner: '',
      direction: 'dispatch',
      page: 1,
      page_size: 50
    });
    for (const text of ['SC-1', '2026-11-02', '逾期 2 天', '2026-11-08', '示例喷塑厂', '前脚管', '哑光黑', '300 支']) {
      expect(body()).toContain(text);
    }
    expect(wrapper.get('thead').text()).toContain('本次实发数量');
    const link = wrapper.findAll('a').find(item => item.text() === 'PS-1')!;
    expect(link.attributes('href')).toBe('/tube/order-1');
    expect(link.attributes('target')).toBe('_blank');
  });

  it('切换到收入沿用已查询的条件，不带上还没查询的输入', async () => {
    await open('/list?owner=示例喷塑厂');
    await wrapper.get('input[aria-label="生产任务单号"]').setValue('未查询');
    await wrapper.get('input[value="receipt"]').setValue(true);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ direction: 'receipt', owner: '示例喷塑厂', task_number: '', page: 1 });
    expect(wrapper.get('thead').text()).toContain('本次实收数量');
  });

  it('查询去掉首尾空格，重置不离开当前页签', async () => {
    await open('/list?direction=receipt');
    await wrapper.get('input[aria-label="生产任务单号"]').setValue(' SC-2 ');
    await wrapper.get('input[aria-label="喷塑厂"]').setValue(' 示例厂 ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ direction: 'receipt', task_number: 'SC-2', owner: '示例厂' });
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ direction: 'receipt', task_number: '', owner: '', follow_up: 'ALL' });
  });

  it('没有记录时说明当前页签，有条件时另作说明', async () => {
    api.mockResolvedValue({ data: [], meta: { total: 0, total_pages: 0 } } as never);
    await open();
    expect(wrapper.text()).toContain('暂无喷塑发出记录');
    wrapper.unmount();
    await open('/list?direction=receipt&follow_up=OVERDUE');
    expect(wrapper.text()).toContain('暂无符合条件的喷塑收入记录');
  });
});
