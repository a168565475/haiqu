export interface TrendPoint {
  x: number;
  y: number;
}

const round = (value: number) => Math.round(value * 100) / 100;

/** 每天一个点，横向居中；给最高点上方的数字留出位置 */
export function trendPoints(counts: number[]): TrendPoint[] {
  const highest = Math.max(1, ...counts);
  return counts.map((count, index) => ({
    x: round(((index + 0.5) / counts.length) * 100),
    y: round(94 - (count / highest) * 66)
  }));
}

/** 平滑曲线：控制点与两端同高，不会画出比实际更高或低于 0 的起伏 */
export function smoothLine(points: TrendPoint[]) {
  return points
    .map((point, index) => {
      const last = points[index - 1];
      if (!last) return `M${point.x},${point.y}`;
      const middle = round((last.x + point.x) / 2);
      return `C${middle},${last.y} ${middle},${point.y} ${point.x},${point.y}`;
    })
    .join(' ');
}

export function smoothArea(points: TrendPoint[]) {
  const first = points[0];
  const last = points.at(-1);
  return first && last ? `${smoothLine(points)} L${last.x},100 L${first.x},100 Z` : '';
}
