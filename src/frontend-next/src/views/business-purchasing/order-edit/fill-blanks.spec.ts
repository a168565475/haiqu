import { describe, expect, it } from 'vitest';
import { readDelivery } from './delivery-text';
import { groupMissing, missingBlanks } from './missing';
import { newBatch, newDraft } from './order-model';
import { depositOf, percentOf, readPayment, writePayment } from './payment-model';

const since = '2026-12-29';
const read = (text: string) => readDelivery(text, since);

describe('交期打什么认什么', () => {
  it('日期：几种写法都行，没写年份取签约以后最近的一天', () => {
    ['1.15', '1/15', '1-15', '1月15', '1月15日', '1月15号前完货', '2027-1-15', '27.1.15', '2027年1月15日前'].forEach(
      text => expect(read(text), text).toMatchObject({ kind: 'DATE', on: '2027-01-15' })
    );
    expect(read('12.30')).toMatchObject({ on: '2026-12-30' });
    expect(read('12.28')).toMatchObject({ on: '2027-12-28' });
  });

  it('天数、分批', () => {
    ['45', '45天', '45天内交货'].forEach(text =>
      expect(read(text), text).toMatchObject({ kind: 'AFTER_READY', days: 45 })
    );
    expect(read('分批')).toMatchObject({ kind: 'BATCHES', count: 2 });
    expect(read('分3批')).toMatchObject({ kind: 'BATCHES', count: 3 });
    expect(read('分五批出货')).toMatchObject({ kind: 'BATCHES', count: 5 });
  });

  it('大概时间：原话留着，估一天用来提醒', () => {
    expect(read('3月左右完货')).toMatchObject({ kind: 'TEXT', text: '3月左右完货', on: '2027-03-15' });
    expect(read('2027年3月中旬')).toMatchObject({ kind: 'TEXT', on: '2027-03-15' });
    expect(read('2月底')).toMatchObject({ on: '2027-02-28' });
    expect(read('3月初')).toMatchObject({ on: '2027-03-05' });
    expect(read('1月25日前完货一半，其余3月')).toMatchObject({ kind: 'TEXT', on: '2027-01-25' });
  });

  it('认不出和不存在的日期当文字，不改成别的日期', () => {
    expect(read('尽快')).toMatchObject({ kind: 'TEXT', text: '尽快', on: null });
    expect(read('2.30')).toMatchObject({ kind: 'TEXT', text: '2.30', on: null });
    expect(read('13.5')).toMatchObject({ kind: 'TEXT', on: null });
    expect(read('  ')).toBeNull();
  });
});

describe('定金', () => {
  const stored = (payment_term: string, deposit_amount = '', deposit_overridden = false) =>
    readPayment({ payment_term, deposit_amount, deposit_overridden }, 1000);

  it('常用比例用现成的写法，别的比例按金额存', () => {
    expect(writePayment({ timing: 'MONTHLY', percent: 20, amount: null }, 1000)).toMatchObject({
      payment_term: 'D20_MONTHLY',
      deposit_overridden: false
    });
    expect(writePayment({ timing: 'ON_DELIVERY', percent: 0, amount: null }, 1000).payment_term).toBe(
      'FULL_ON_DELIVERY'
    );
    expect(writePayment({ timing: 'ON_DELIVERY', percent: 50, amount: null }, 1000)).toEqual({
      payment_term: 'D20_ON_DELIVERY',
      deposit_overridden: true,
      deposit_amount: '500.00'
    });
    expect(writePayment({ timing: '', percent: 20, amount: null }, 1000).payment_term).toBe('');
    expect(writePayment({ timing: 'MONTHLY', percent: null, amount: 0 }, 1000).payment_term).toBe('FULL_MONTHLY');
  });

  it('读回来：整数比例接着按比例算，零散金额就固定不变', () => {
    const half = stored('D20_ON_DELIVERY', '500.00', true);
    expect(half).toEqual({ timing: 'ON_DELIVERY', percent: 50, amount: null });
    expect(depositOf(half, 2000)).toBe(1000);
    const odd = stored('D20_ON_DELIVERY', '333.33', true);
    expect(depositOf(odd, 2000)).toBe(333.33);
    expect(percentOf(odd, 1000)).toBe(33.33);
    expect(stored('')).toEqual({ timing: '', percent: null, amount: null });
    expect(stored('OTHER', '9').amount).toBe(9);
  });
});

describe('还差哪里', () => {
  const options = {
    buyers: [],
    suppliers: [],
    employees: [],
    payment_terms: [],
    template: null,
    phrases: [],
    me: '',
    sees_supplier: true
  };

  it('空白新单列出全部，填一样少一样', () => {
    const draft = newDraft(options, since);
    const labels = () => groupMissing(missingBlanks(draft)).map(row => row.label);
    expect(labels()).toEqual(['合同编号', '业务', '购货单位', '供货单位', '品名', '数量', '单价', '交期', '付款方式']);
    draft.order_no = 'T1';
    draft.delivery_kind = 'TEXT';
    draft.delivery_text = '尽快';
    expect(labels()).not.toContain('合同编号');
    expect(labels()).toContain('大概哪天');
  });

  it('分批：缺日期、加起来不对都指出来', () => {
    const draft = newDraft(options, since);
    const [line] = draft.products[0].lines;
    Object.assign(line, { quantity: '100', color: '灰' });
    draft.delivery_kind = 'BATCHES';
    draft.batches = [{ ...newBatch(), delivery_on: '2027-01-01', quantities: { [line.key]: '40' } }, newBatch()];
    const labels = missingBlanks(draft).map(row => row.label);
    expect(labels).toEqual(expect.arrayContaining(['第2批交期', '灰分批数量']));
    draft.batches[1].quantities[line.key] = '60';
    expect(missingBlanks(draft).map(row => row.label)).not.toContain('灰分批数量');
  });
});
