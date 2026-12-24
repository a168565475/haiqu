import { watch } from 'vue';
import type { Ref } from 'vue';

// 组件表格只有这一层是数据；页面自己写的表格直接取
const bodies = ':is(.el-table__body, table:not([class*="el-table"]))';

/** 某个明细表里的全部数据行，按显示顺序 */
export const tableRows = (selector: string) => [
  ...document.querySelectorAll<HTMLTableRowElement>(`${selector} ${bodies} > tbody > tr`)
];

/** 把用户正在填的行号记到 row；光标离开表格后保持原值 */
export function followFocusedRow(focused: Ref<Element | null>, selector: string, row: Ref<number>) {
  watch(focused, element => {
    const current = element?.closest('tr');
    const index = current ? tableRows(selector).indexOf(current) : -1;
    if (index >= 0) row.value = index;
  });
}

/** 从正在填的那行往下排，到底了再回到前面没填的 */
export const fromRow = <T>(rows: T[], start: number) => [...rows.slice(start), ...rows.slice(0, start)];
