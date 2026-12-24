/** 相邻同组的行合并成一格，返回 [行数, 列数]；被合并的行返回 [0, 0] */
export function mergedSpan<Row>(rows: Row[], rowIndex: number, key: (row: Row) => string): [number, number] {
  const current = key(rows[rowIndex]);
  if (rowIndex > 0 && key(rows[rowIndex - 1]) === current) return [0, 0];
  let end = rowIndex + 1;
  while (end < rows.length && key(rows[end]) === current) end += 1;
  return [end - rowIndex, 1];
}
