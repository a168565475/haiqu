export interface RowAction<Key extends string = string> {
  key: Key;
  label: string;
  danger?: boolean;
  divided?: boolean;
  disabled?: boolean;
  /** 悬停说明；操作不可用时写明原因 */
  title?: string;
  /** 不常用的操作，只有两个时也收进「更多」 */
  inMenu?: boolean;
}
