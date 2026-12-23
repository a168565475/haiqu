/** accent 正常或完成，warn 进行中，bad 不良或逾期，strong 重点文字 */
export type BoardTone = 'accent' | 'warn' | 'bad' | 'strong';

export interface BoardMetric {
  label: string;
  /** 无权查看或算不出时为 null，显示“—” */
  value: string | number | null;
  tone?: BoardTone;
  /** good：这个变化方向对工厂是好事，例如不良品减少 */
  comparison?: { text: string; direction: 'up' | 'down'; good: boolean };
}

export interface BoardColumn {
  key: string;
  label: string;
  width: string;
  tone?: BoardTone;
  align?: 'right';
}

export type BoardRow = Record<string, string | number>;

export interface BoardProcess {
  label: string;
  state: 'done' | 'working' | 'waiting' | 'unknown';
  /** 算不出时为 null */
  percent: number | null;
  /** 计划完成日期等补充说明 */
  note: string;
  /** 算不出进度的原因 */
  reason: string;
  overdue: boolean;
}

export interface BoardOrder {
  id: string;
  number: string;
  productCode: string;
  product: string;
  specification: string;
  planned: string;
  priority: string;
  /** 没有排产时为空，status 说明原因 */
  processes: BoardProcess[];
  status: string;
}

export interface BoardShare {
  id?: string;
  name: string;
  value: number;
}
