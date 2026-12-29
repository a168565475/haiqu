/** 一列里每一行占几行：合并后的第一行写行数，被合并掉的写 0 */
export type CellSizes = number[];

export function mergeRows(count: number, joins: (previous: number, current: number) => boolean): CellSizes {
  const sizes = Array.from({ length: count }, () => 1);
  let start = 0;
  for (let row = 1; row < count; row += 1) {
    if (joins(row - 1, row)) {
      sizes[start] += 1;
      sizes[row] = 0;
    } else start = row;
  }
  return sizes;
}

/** 左边一列在这几行里还分着，才画括号；左边已经合成一格就不重复画 */
export const needsBrace = (sizes: CellSizes, left: CellSizes, row: number) =>
  sizes[row] > 1 && left.slice(row + 1, row + sizes[row]).some(size => size > 0);

/** 这一行的格子从第几行到第几行 */
export function cellBounds(sizes: CellSizes, row: number) {
  let first = row;
  while (first > 0 && sizes[first] === 0) first -= 1;
  return { first, last: first + Math.max(sizes[first] ?? 1, 1) - 1 };
}

export interface CellSpan {
  /** 占几行；0 是并进上面那格了 */
  size: number;
  /** 左边一列还分着，用右括号括到这一格 */
  brace: boolean;
}
export type TextSpans = Record<string, CellSpan>;

/**
 * 只看文字的列：上下几行写的一样就合成一格。
 * columns 按显示顺序写，不合并的列写 null；没写清楚的（空、“—”、“未知”、“未记录”）不算一样。
 */
export function textSpans<Row>(
  rows: Row[],
  columns: (readonly [key: string, text: (row: Row) => string] | null)[]
): TextSpans[] {
  const unclear = ['', '—', '未知', '未记录'];
  const single = rows.map(() => 1);
  const sizes = columns.map(column => {
    if (!column) return single;
    const texts = rows.map(column[1]);
    return mergeRows(rows.length, (above, below) => !unclear.includes(texts[above]!) && texts[above] === texts[below]);
  });
  return rows.map((_, row) =>
    Object.fromEntries(
      columns.flatMap((column, index) =>
        column
          ? [
              [
                column[0],
                { size: sizes[index]![row]!, brace: index > 0 && needsBrace(sizes[index]!, sizes[index - 1]!, row) }
              ]
            ]
          : []
      )
    )
  );
}
