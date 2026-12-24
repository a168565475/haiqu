import type { GuideStep } from '@/hooks/use-step-guide';
import { fromRow, tableRows } from './table-rows';

/** 入库表里的一行，各种入库单都先换成这个样子 */
export interface ReceiptGuideRow {
  /** 只有一行时可以不写 */
  name: string;
  unit: string;
  /** 这次最多能入多少，0 表示现在不能入 */
  max: number;
  value: string;
  /** 填得不对时的说明 */
  error: string;
}

export interface ReceiptQuantities {
  phase: number;
  /** 明细表所在的区 */
  area: string;
  rows: ReceiptGuideRow[];
  /** 用户正在填或刚填过的那一行 */
  line: number;
  restSkipped: boolean;
  skipRest: () => void;
}

export const receiptCount = (value: number | string) => Number(value).toLocaleString('zh-CN');
const isBlank = (row: ReceiptGuideRow) => !Number(row.value) && !row.error;
export const isReceived = (row: ReceiptGuideRow) => Number(row.value) > 0 && !row.error;
export const receivedText = (row: ReceiptGuideRow) =>
  `${row.name || '这次入库'}：${receiptCount(row.value)} ${row.unit}`;

/** 一行一行问这次入多少；没有的可以一次跳过 */
export function receiptQuantitySteps(source: ReceiptQuantities): GuideStep[] {
  const { phase, area, rows, line, restSkipped, skipRest } = source;
  const anyReceived = rows.some(isReceived);
  const several = rows.filter(row => row.max > 0).length > 1;

  return fromRow(
    rows.map((row, index) => ({ row, index })),
    line
  )
    .filter(({ row }) => row.max > 0 || row.error)
    .map(({ row, index }) => {
      const name = row.name && `「${row.name}」`;
      const blank = isBlank(row);
      return {
        key: `quantity:${index}`,
        phase,
        text: row.error ? `${name}填得不对：${row.error}。` : `${name}这次入库多少${row.unit}？`,
        tip: row.error
          ? '改好按回车。'
          : `最多能入 ${receiptCount(row.max)} ${row.unit}。填完按回车。${several && blank ? '这次没有就空着，直接点有的那一行。' : ''}`,
        target: () => tableRows(area)[index]?.querySelector('input')?.closest('.el-input'),
        done: isReceived(row) || (blank && restSkipped),
        hold: 'typing',
        autoFocus: true,
        action: blank && anyReceived ? { label: '其余的没有，去提交', run: skipRest } : undefined
      };
    });
}

/** 上次提交没等到回话：只能核对，不能另交一次 */
export const receiptPendingStep = (phase: number, target: GuideStep['target']): GuideStep => ({
  key: 'pending',
  phase,
  text: '上次提交还没收到回话，点「核对本次提交」再问一次。',
  tip: '不会重复入库。',
  target,
  done: false
});

export const receiptBlockedStep = (reason: string, changeTask: () => void): GuideStep => ({
  key: 'blocked',
  phase: 0,
  text: '这张单现在不能入库。',
  tip: reason,
  done: false,
  action: { label: '换一张单', run: changeTask }
});
