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
