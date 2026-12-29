import { describe, expect, it } from 'vitest';
import { plainPrice, wageTotal } from '@/utils/wage-total';
import { newRow, parseRows, rowsInput, rowsProblem } from './scheme-rows';

const read = (text: string) => parseRows(text).map(({ name, price, times }) => [name, price, times]);

describe('方案里的工序', () => {
  it('总价是单价乘次数，不带浮点误差', () => {
    expect(wageTotal('0.04', '3')).toBe('0.12');
    expect(wageTotal('0.1', '3')).toBe('0.3');
    expect(wageTotal('.5', '2')).toBe('1');
    expect(wageTotal('12', '10')).toBe('120');
    expect([
      wageTotal('', '1'),
      wageTotal('.', '1'),
      wageTotal('1e3', '1'),
      wageTotal('1', '0'),
      wageTotal('1', '1.5')
    ]).toEqual(['', '', '', '', '']);
    expect([plainPrice('0.0400'), plainPrice('10.0000'), plainPrice('100'), plainPrice(null)]).toEqual([
      '0.04',
      '10',
      '100',
      ''
    ]);
  });

  it('从 Excel 粘贴时认得序号、单价和次数', () => {
    expect(read('1\t铆交叉\t0.04\t3\r\n2\t组架\t0.15\n\n套袋')).toEqual([
      ['铆交叉', '0.04', '3'],
      ['组架', '0.15', '1'],
      ['套袋', '', '1']
    ]);
  });

  it('手打的也认，工序名里的数字不动', () => {
    expect(read('铆交叉 0.04 3\n短管穿13管套 0.05\n第4次冲孔\n打 螺丝 0.1')).toEqual([
      ['铆交叉', '0.04', '3'],
      ['短管穿13管套', '0.05', '1'],
      ['第4次冲孔', '', '1'],
      ['打 螺丝', '0.1', '1']
    ]);
  });

  it('存之前说清是哪一行不对，空行不算', () => {
    const good = newRow({ name: '铆交叉', price: '0.04', times: '3' });
    expect(rowsProblem([newRow()], true)).toBe('至少填一道工序。');
    expect(rowsProblem([good, newRow({ price: '1' })], true)).toContain('第 2 行没填工序名称');
    expect(rowsProblem([good, newRow({ name: ' 铆交叉 ' })], true)).toContain('重复');
    expect(rowsProblem([good, newRow({ name: '套袋', price: '一毛' })], true)).toContain('第 2 行的单价');
    expect(rowsProblem([good, newRow({ name: '套袋', times: '0' })], true)).toContain('第 2 行的次数');
    expect(rowsProblem([good, newRow(), newRow({ name: '套袋' })], true)).toBe('');
    expect(rowsInput([good, newRow(), newRow({ name: '套袋' })], true)).toEqual([
      { name: '铆交叉', unit_price: '0.04', times_per_product: 3 },
      { name: '套袋', unit_price: null, times_per_product: null }
    ]);
  });
});
