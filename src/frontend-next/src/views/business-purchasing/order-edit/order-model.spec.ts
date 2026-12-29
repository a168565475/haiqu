import { describe, expect, it } from 'vitest';
import type { OrderContent } from '@/types/businessPurchasing';
import {
  cents,
  deliverySentence,
  fromContent,
  lineAmount,
  newBatch,
  newLine,
  newProduct,
  orderTotals,
  toPayload,
  wrongCount
} from './order-model';
import { cleanNumber, isTable, parsePastedLines } from './paste-lines';

const line = (values: object) => ({ ...newLine(), ...values });
const content = {
  order_no: 'T1',
  deposit_amount: '1000.20',
  deposit_overridden: false,
  payment_term: 'D20_ON_DELIVERY',
  clauses: [{ key: 'goods', title: '供货说明', body: '' }],
  attachments: [],
  template_outdated: false,
  products: [
    {
      id: 'p1',
      name: '椅',
      specs: [{ label: '布料', value: '600D' }],
      note: '',
      internal_note: '',
      images: [{ id: 'f1', name: 'a.png', content_type: 'image/png', url: '/x' }],
      lines: [
        {
          id: 'l1',
          key: 'l1',
          color: '灰',
          color_image: null,
          quantity: 200,
          cartons: '50.00',
          unit_price: '10.5000',
          amount: '2100.00',
          is_sample: false
        }
      ]
    }
  ],
  batches: [{ id: 'b1', delivery_on: '2027-01-01', note: '', quantities: { l1: 200 } }]
} as unknown as OrderContent;

describe('从 Excel 粘贴', () => {
  it('认得千分位、货币符号和空格', () => {
    expect(parsePastedLines('灰色\t200\t50\t¥1,200.50').rows).toEqual([
      { color: '灰色', quantity: '200', cartons: '50', unit_price: '1200.50' }
    ]);
    expect(cleanNumber(' 1,200 ', true)).toBe('1200');
    expect(cleanNumber('200.0', true)).toBe('200');
  });

  it('认不出的留原文并指出来，不当成 0', () => {
    const { rows, errors } = parsePastedLines('黑\t三百\t1\t2\n白\t12.5\t\t3');
    expect(rows).toEqual([
      { color: '黑', quantity: '三百', cartons: '1', unit_price: '2' },
      { color: '白', quantity: '12.5', cartons: '', unit_price: '3' }
    ]);
    expect(errors).toEqual([
      { row: 1, column: 2, text: '三百' },
      { row: 2, column: 2, text: '12.5' }
    ]);
  });

  it('中间的空行占位，数量不会串到别的颜色', () => {
    expect(parsePastedLines('200\n\n300\n', 'quantity').rows).toEqual([
      { quantity: '200' },
      { quantity: '' },
      { quantity: '300' }
    ]);
  });

  it('从数量那一列开始贴，对到数量和件数；带换行的格子算一格', () => {
    expect(parsePastedLines('100\t10\r\n200\t20\r\n', 'quantity').rows).toEqual([
      { quantity: '100', cartons: '10' },
      { quantity: '200', cartons: '20' }
    ]);
    expect(parsePastedLines('"灰\n二"\t5').rows).toEqual([{ color: '灰\n二', quantity: '5' }]);
    expect([isTable('100'), isTable('100\n'), isTable('1\t2')]).toEqual([false, false, true]);
  });
});

describe('金额', () => {
  it('四舍五入到分，样品行不算', () => {
    expect(lineAmount(line({ quantity: '3', unit_price: '0.3333' }))).toBe(1);
    expect(cents(1.005)).toBe(1.01);
    const product = {
      ...newProduct(),
      lines: [line({ quantity: '3', unit_price: '32.5' }), line({ quantity: '1', unit_price: '9', is_sample: true })]
    };
    expect(orderTotals({ products: [product] })).toEqual({ quantity: 3, cartons: 0, amount: 97.5 });
  });
});

describe('读出来和存回去', () => {
  it('去掉多余的零，存回去是同样的内容', () => {
    const draft = fromContent(content);
    expect(draft.products[0].lines[0]).toMatchObject({ quantity: '200', cartons: '50', unit_price: '10.5' });
    const payload = toPayload(draft);
    expect(payload.products[0]).toMatchObject({
      id: 'p1',
      image_ids: ['f1'],
      lines: [{ id: 'l1', key: 'l1', quantity: '200', color_image_id: null }]
    });
    expect(payload.batches[0]).toMatchObject({ id: 'b1', quantities: { l1: 200 } });
    expect(payload.deposit_amount).toBeNull();
  });

  it('没填的规格和空的批次数量不提交', () => {
    const draft = fromContent(content);
    draft.products.push(newProduct());
    draft.batches.push({ ...newBatch(), quantities: { l1: '', x: '0' } });
    const payload = toPayload(draft);
    expect(payload.products[1].specs).toEqual([]);
    expect(payload.batches[1].quantities).toEqual({});
  });

  it('千分位去掉再提交；删掉的颜色行不留在批次里', () => {
    const draft = fromContent(content);
    draft.products[0].lines[0].quantity = '1,200';
    draft.batches[0].quantities = { l1: '1,200', gone: '5' };
    const payload = toPayload(draft);
    expect(payload.products[0].lines[0].quantity).toBe('1200');
    expect(payload.batches[0].quantities).toEqual({ l1: 1200 });
  });

  it('数得出有几格不是数字', () => {
    const draft = fromContent({ ...content, delivery_kind: 'BATCHES' });
    expect(wrongCount(draft)).toBe(0);
    draft.products[0].lines[0].quantity = '三百';
    draft.batches[0].quantities = { l1: 'x' };
    draft.deposit_amount = '约一千';
    expect(wrongCount(draft)).toBe(3);
  });
});

describe('合同上的交期', () => {
  const base = { delivery_kind: 'DATE', delivery_on: null, delivery_days: null, delivery_text: '', batches: [] };
  const say = (values: object, hasDeposit = true) => deliverySentence({ ...base, ...values } as never, hasDeposit);

  it('四种写法都给出完整一句，没填完先不显示', () => {
    expect(say({ delivery_on: '2027-01-15' })).toBe('2027年1月15日前完货。');
    expect(say({ delivery_kind: 'AFTER_READY', delivery_days: 45 })).toBe(
      '合同确认后，付清定金、确认好唛头和样品起45天内完货。'
    );
    expect(say({ delivery_kind: 'AFTER_READY', delivery_days: 45 }, false)).not.toContain('定金');
    expect(say({ delivery_kind: 'TEXT', delivery_text: '3月左右完货' })).toBe('3月左右完货。');
    const batches = [{ delivery_on: '2027-01-20' }, { delivery_on: '2027-02-20' }];
    expect(say({ delivery_kind: 'BATCHES', batches })).toBe('分批完货：第1批2027年1月20日前，第2批2027年2月20日前。');
    expect([say({}), say({ delivery_kind: 'AFTER_READY' }), say({ delivery_kind: 'BATCHES', batches: [{}] })]).toEqual([
      '',
      '',
      ''
    ]);
  });
});
