import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchSewingTracking } from '@/api/sewingTracking';
import { button, mountListPage } from '@/test/list-page';
import type { DeliveryReminder } from '@/types/deliveryReminders';
import type { SewingTrackingRow } from '@/types/sewingTracking';
import { dispatchDates, quantityText, receivedQuantities, returnDates, unitPriceText } from './sewing-display';
import SewingTracking from './index.vue';

vi.mock('@/api/sewingTracking', () => ({ fetchSewingTracking: vi.fn() }));
const api = vi.mocked(fetchSewingTracking);

const reminder: DeliveryReminder = {
  status: 'OVERDUE',
  label: '逾期 3 天',
  due: '2026-11-05',
  quantity: '20.0000',
  unit: '套',
  action: '催回厂',
  owner: '示例加工点',
  reference: '',
  reason: '',
  shared: false
};
const row: SewingTrackingRow = {
  id: 'sew-1',
  task_number: 'SC-1',
  process: 'SEWING',
  product_name: '示例椅',
  part_name: '椅面',
  product_image_url: '',
  color: '灰色',
  factory_name: '示例加工点',
  factory_phone: '000-0000',
  unit_prices: [{ amount: '3.5000', unit: '套' }],
  planned_dispatch_dates: ['2026-10-20'],
  dispatch_dates: ['2026-10-21', '2026-10-23'],
  expected_return_dates: ['2026-11-01', '2026-11-05'],
  last_receipt_date: null,
  sent: [{ quantity: '100', unit: '套' }],
  received: [{ quantity: '80', unit: '套' }],
  transferred: [],
  factory_remaining: [{ quantity: '20', unit: '套' }],
  not_sent: [{ quantity: null, unit: '套' }],
  reminder,
  products: []
};

let wrapper: VueWrapper;
async function open(url = '/list') {
  wrapper = (await mountListPage(SewingTracking, url, [])).wrapper;
}
const lastQuery = () => api.mock.lastCall![0];

beforeEach(() => {
  vi.clearAllMocks();
  api.mockResolvedValue({ data: [row], meta: { total: 1, page: 1, page_size: 50, total_pages: 1 } });
});
afterEach(() => wrapper?.unmount());

describe('布面跟踪单', () => {
  it('默认读取全部交期状态，数量、日期和欠量都能看到', async () => {
    await open();
    expect(lastQuery()).toEqual({ task_number: '', follow_up: 'ALL', owner: '', page: 1, page_size: 50 });
    const text = wrapper.get('.el-table__body').text();
    for (const value of ['SC-1', '逾期 3 天', '欠 20 套', '椅面 · 车缝', '灰色', '000-0000', '100 套', '80 套']) {
      expect(text).toContain(value);
    }
    expect(text).toContain('待核（套）');
    expect(text).toContain('2026-10-21 / 2026-10-23');
    expect(text).toContain('3.5 元/套');
  });

  it('正在提醒的日期排在最前面', () => {
    expect(returnDates(row)[0].text).toBe('2026-11-05 / 2026-11-01');
    expect(dispatchDates(row)[0].text).toBe('2026-10-20');
    const waiting = { ...row, reminder: { ...reminder, action: '我方待发', due: '2026-10-25' } };
    expect(dispatchDates(waiting)[0].text).toBe('2026-10-25 / 2026-10-20');
    expect(returnDates(waiting)[0].text).toBe('2026-11-01 / 2026-11-05');
  });

  it('有丝印点直送才列出直送数量，多种单位逐个列出', () => {
    expect(receivedQuantities(row).map(item => item.label)).toEqual(['已回', '还欠']);
    const direct = { ...row, transferred: [{ quantity: '5', unit: '套' }] };
    expect(receivedQuantities(direct)[1]).toEqual({ label: '直送', text: '5 套' });
    expect(
      quantityText([
        { quantity: '5', unit: '套' },
        { quantity: null, unit: '' }
      ])
    ).toBe('5 套 / 待核');
    expect(unitPriceText([])).toBe('');
  });

  it('查询去掉首尾空格，重置恢复全部', async () => {
    await open('/list?follow_up=OVERDUE');
    expect(lastQuery().follow_up).toBe('OVERDUE');
    await wrapper.get('input[aria-label="生产任务单号"]').setValue(' SC-2 ');
    await wrapper.get('input[aria-label="责任方"]').setValue(' 示例加工点 ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ task_number: 'SC-2', owner: '示例加工点', follow_up: 'OVERDUE', page: 1 });
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ task_number: '', owner: '', follow_up: 'ALL' });
  });

  it('读取失败显示原因并可重试', async () => {
    api.mockRejectedValueOnce(new Error('offline'));
    await open();
    expect(wrapper.text()).toContain('加载布面跟踪单失败，请稍后重试。');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('SC-1');
  });
});
