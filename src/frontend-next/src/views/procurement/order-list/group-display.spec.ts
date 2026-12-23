import { describe, expect, it } from 'vitest';
import { groupProducts, groupStatusTag, totalPurchaseProgress } from './group-display';
import { groupFixture } from './test-fixtures';

function progressOf(percentages: string[]) {
  const { progress } = groupFixture();
  progress.lines = percentages.map(percent => ({
    ...progress.lines[0],
    progress_percent: percent,
    is_satisfied: Number(percent) >= 100
  }));
  progress.line_count = percentages.length;
  progress.satisfied_line_count = progress.lines.filter(line => line.is_satisfied).length;
  progress.status = progress.satisfied_line_count === percentages.length ? 'COMPLETED' : 'PURCHASING';
  return progress;
}

describe('总采购进度', () => {
  it.each([
    ['未入库', ['0', '0'], 0],
    ['部分入库等权平均', ['20', '80'], 50],
    ['超采先封顶不能抵消未入库材料', ['150', '0'], 50],
    ['全部实际达标', ['100', '180'], 100],
    ['11 项材料', ['80', '80', '80', '80', '45.4545', '50', '50', '50', '100', '100', '100'], 74.1]
  ])('%s', (_name, percentages, expected) => {
    expect(totalPurchaseProgress(progressOf(percentages))).toBe(expected);
  });

  it('已四舍五入到 100 但未达标的材料不显示为完成', () => {
    expect(totalPurchaseProgress(groupFixture().progress)).toBe(99.9);
  });

  it.each(['UNKNOWN', 'null', 'empty', 'missing-line', 'invalid-number', 'inconsistent-count'])(
    '来源异常 %s 时待核对',
    issue => {
      const { progress } = groupFixture();
      if (issue === 'UNKNOWN') progress.status = 'UNKNOWN';
      if (issue === 'null') progress.lines[0].progress_percent = null;
      if (issue === 'empty') Object.assign(progress, { lines: [], line_count: 0 });
      if (issue === 'missing-line') progress.line_count = 3;
      if (issue === 'invalid-number') progress.lines[0].progress_percent = 'NaN';
      if (issue === 'inconsistent-count') progress.satisfied_line_count = 2;
      expect(totalPurchaseProgress(progress)).toBeNull();
    }
  );
});

describe('采购需求显示', () => {
  it('手动完成的需求按显示状态标记，来源待核对也不例外', () => {
    const group = groupFixture({ display_status: 'COMPLETED' });
    group.progress.status = 'UNKNOWN';
    expect(groupStatusTag(group)).toEqual({ label: '采购完成', tone: 'done' });
    expect(groupStatusTag({ ...group, display_status: undefined })).toEqual({ label: '来源待核对', tone: 'waiting' });
  });

  it('订单量保留大数字精度；缺数量时不单独显示单位', () => {
    const group = groupFixture();
    group.product!.order_quantity = '9007199254740993.1234';
    expect(groupProducts(group)[0].quantity).toBe('9,007,199,254,740,993.1234 套');
    group.product!.order_quantity = null;
    expect(groupProducts(group)[0].quantity).toBe('—');
  });
});
