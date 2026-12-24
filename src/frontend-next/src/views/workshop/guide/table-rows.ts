import { watch } from 'vue';
import type { Ref } from 'vue';

const bodies = ':is(.el-table__body, .metal-receipt-table, .assembly-receipt-table)';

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
