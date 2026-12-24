import { expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { outsourcingCheckSteps } from './outsourcing-check-steps';
import type { OutsourcingCheck } from './outsourcing-check-steps';

const line = (extra = {}) => ({
  id: 'line',
  part_name: '床头管',
  product_name: '行军床',
  unit: '支',
  received_quantity: '1000',
  defective: '0',
  reason: '',
  zone: null,
  ...extra
});
const check = (rows: ReturnType<typeof line>[], extra = {}) =>
  ({
    detail: { id: 'r', disposition_zones: { DEFECTIVE: [{ id: 'bad', name: '不良品区' }], AVAILABLE: [] } },
    rows,
    loading: false,
    saving: false,
    error: '',
    needsRefresh: false,
    editable: true,
    finished: false,
    accepted: (row: { defective: string }) =>
      Number(row.defective) <= 1000 ? String(1000 - Number(row.defective)) : '',
    destination: (row: { defective: string }) => (Number(row.defective) ? 'DEFECTIVE' : null),
    ...extra
  }) as unknown as OutsourcingCheck;
const say = (value: OutsourcingCheck, ...settled: string[]) =>
  currentStep(outsourcingCheckSteps(value, guideContext(...settled)));

it('教我检验加工厂的货：全好直接提交；有坏的要写原因、挪库区', () => {
  expect(say(check([line()])).action?.label).toBe('全部合格');
  expect(say(check([line()]), 'checked')).toMatchObject({ list: ['1 样全部合格'] });
  expect(say(check([line({ defective: '2000' })]), 'checked').text).toBe('「床头管」有多少是坏的？');
  expect(say(check([line({ defective: '3' })]), 'checked').text).toBe('「床头管」坏在哪？写一下。');
  expect(say(check([line({ defective: '3', reason: '掉漆' })]), 'checked').text).toBe('「床头管」坏的挪到哪个库区？');
  expect(say(check([line({ defective: '3', reason: '掉漆', zone: 'bad' })]), 'checked')).toMatchObject({
    text: '核对一下，对了就点「确认质检」。',
    list: ['床头管：坏 3 支']
  });
  expect(say(check([line()], { editable: false })).text).toBe('这一批不用再检验。');
});
