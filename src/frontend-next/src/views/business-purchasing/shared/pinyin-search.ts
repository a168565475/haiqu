interface Searchable {
  pinyin: string;
}

/** 按汉字或拼音找；首字母开头就对上的排前面，比如 rs 先出锐升 */
export function searchByPinyin<Row extends Searchable>(
  rows: Row[],
  keyword: string,
  names: (row: Row) => string[]
): Row[] {
  const text = keyword.trim().toLowerCase();
  if (!text) return rows;
  const rank = (row: Row) => {
    const words = [...names(row).map(name => name.toLowerCase()), ...row.pinyin.split(' ')];
    if (words.some(word => word.startsWith(text))) return 0;
    return words.some(word => word.includes(text)) ? 1 : 2;
  };
  return rows
    .map(row => ({ row, order: rank(row) }))
    .filter(item => item.order < 2)
    .sort((left, right) => left.order - right.order)
    .map(item => item.row);
}
