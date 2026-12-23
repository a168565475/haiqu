export interface TodoItem<Key extends string = string> {
  key: Key;
  title: string;
  /** null 表示没有权限或口径缺失，不能显示成 0 */
  count: number | null | undefined;
  unit: string;
  hint?: string;
  /** 有数量时用什么颜色提醒 */
  tone?: 'danger' | 'warning';
  /** 悬停说明 */
  tip?: string;
  /** 作为筛选开关时的选中状态 */
  pressed?: boolean;
  disabled?: boolean;
}

export const countText = (count: number | null | undefined) =>
  count === null || count === undefined ? '—' : count.toLocaleString('zh-CN');
