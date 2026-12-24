import { describe, expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { outsourcingSteps } from './outsourcing-steps';
import type { OutsourcingEntry } from './outsourcing-steps';

const row = (name: string, quantity = '', extra = {}) => ({
  id: name,
  name,
  quantity,
  unit: '支',
  missing: '',
  invalid: false,
  ...extra
});
const entry = (extra: Partial<OutsourcingEntry> = {}): OutsourcingEntry => ({
  mode: 'DISPATCH',
  busy: false,
  finished: false,
  pending: false,
  blocked: '',
  issue: '',
  missing: [],
  perLineSources: false,
  filled: false,
  rows: [row('靠背管'), row('前脚管')],
  ...extra
});
const say = (value: OutsourcingEntry, ...settled: string[]) =>
  currentStep(outsourcingSteps(value, guideContext(...settled)));

describe('教我委外发料和收货', () => {
  it('发料：填好数量，没选来源的那一行要补，再核对提交', () => {
    expect(say(entry()).text).toContain('这次发出去多少？');
    expect(say(entry()).action).toBeUndefined();
    const filled = entry({ filled: true, perLineSources: true, rows: [row('靠背管', '50'), row('前脚管')] });
    expect(say(filled).action?.label).toBe('都填好了');
    expect(say(filled).tip).toContain('改右边的「来源」');
    const noSource = { ...filled, rows: [row('靠背管', '50', { missing: '靠背管发料来源' })] };
    expect(say(noSource, 'counted').text).toBe('「靠背管」从哪里拿的？');
    expect(say(filled, 'counted')).toMatchObject({
      text: '核对一下，对了就点「确认材料发出」。',
      list: ['靠背管：50 支']
    });
  });

  it('收货：合单先选颜色，再选仓和库区', () => {
    const base = entry({
      mode: 'RECEIPT',
      colors: { label: '入库产品颜色', count: 0 },
      missing: ['入库仓库', '入库库区']
    });
    expect(say(base).text).toBe('这次收回来的是哪几种颜色？');
    const chosen = { ...base, colors: { label: '入库产品颜色', count: 2 } };
    expect(say(chosen).text).toBe('放进哪个仓？');
    expect(say({ ...chosen, missing: ['入库库区'] }).text).toBe('放在哪个库区？');
    expect(
      say({ ...chosen, missing: [], filled: true, rows: [row('管套', '1.5', { invalid: true })] }, 'counted').text
    ).toBe('「管套」只能填整数，比如 50。');
  });

  it('提交不成功、办不了、上次没有结果，都照实说', () => {
    expect(say(entry({ filled: true, issue: '靠背管：本次最多可发 20 支。' }), 'counted')).toMatchObject({
      text: '还差一点才能提交。',
      tip: '靠背管：本次最多可发 20 支。'
    });
    expect(say(entry({ blocked: '当前没有此委外总单的办理权限。' })).tip).toContain('办理权限');
    expect(say(entry({ pending: true })).text).toContain('核对本次提交');
  });
});
