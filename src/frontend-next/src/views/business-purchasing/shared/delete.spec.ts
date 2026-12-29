import { ElMessage, ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail, Sample } from '@/types/businessPurchasing';
import { orderDeleteLines, removeOrder, removeSample, sampleDeleteLines } from './delete';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: vi.fn() }));

const order = (changes: object = {}) =>
  ({
    order_no: 'T1',
    contracts: [{}, {}],
    payments: [
      { status: 'PAID', amount: '1000.20' },
      { status: 'REJECTED', amount: '5' }
    ],
    shipments: [{}],
    invoices: [],
    adjustments: [{ fixed: true }],
    allowed_actions: ['delete'],
    ...changes
  }) as unknown as OrderDetail;

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(ElMessage, 'success').mockReturnValue({} as never);
});

describe('删除', () => {
  it('删之前说清楚连着删掉什么', () => {
    expect(orderDeleteLines(order())).toEqual([
      '一起删掉：2 版合同、2 笔付款申请、1 次出货、1 笔扣款加款',
      '已经付过 1,000.20，付款记录也会删掉',
      '抵在这张订单上的样品费会回到“待退”'
    ]);
    const sample = { fee: '300', fee_paid_on: '2026-12-29', offset_order: { order_no: 'T1' } } as Sample;
    expect(sampleDeleteLines(sample)).toHaveLength(2);
    expect(orderDeleteLines(order({ contracts: [], payments: [], shipments: [], adjustments: [] }))).toEqual([]);
  });

  it('点了取消不删；确认才删；没权限的说明原因', async () => {
    vi.mocked(api.fetchBizOrder).mockResolvedValue({ data: order(), etag: 'e' });
    const ask = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    expect(await removeOrder('o1')).toBe(false);
    expect(api.deleteBizOrder).not.toHaveBeenCalled();
    ask.mockResolvedValue('confirm' as never);
    expect(await removeOrder('o1')).toBe(true);
    expect(api.deleteBizOrder).toHaveBeenCalledWith('o1', 'e');
    const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never);
    vi.mocked(api.fetchBizSample).mockResolvedValue({ allowed_actions: ['edit'] } as Sample);
    expect(await removeSample('y1')).toBe(false);
    expect(warn).toHaveBeenCalled();
    expect(api.deleteBizSample).not.toHaveBeenCalled();
  });
});
