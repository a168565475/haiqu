import { expect, it } from 'vitest';
import { smoothArea, smoothLine, trendPoints } from './trend-path';

it('最高的一天在最上面，全是 0 时是一条底线，曲线不超出两端的高度', () => {
  const points = trendPoints([0, 1, 3, 0]);
  expect(points).toEqual([
    { x: 12.5, y: 94 },
    { x: 37.5, y: 72 },
    { x: 62.5, y: 28 },
    { x: 87.5, y: 94 }
  ]);
  expect(trendPoints([0, 0]).map(point => point.y)).toEqual([94, 94]);
  expect(smoothLine(points)).toBe('M12.5,94 C25,94 25,72 37.5,72 C50,72 50,28 62.5,28 C75,28 75,94 87.5,94');
  expect(smoothArea(points).endsWith('L87.5,100 L12.5,100 Z')).toBe(true);
  expect(smoothArea([])).toBe('');
});
