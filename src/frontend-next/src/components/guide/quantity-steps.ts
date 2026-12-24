import type { GuideStep } from '@/hooks/use-step-guide';
import { fromRow, tableRows } from './table-rows';

/** 明细表里要填数量的一行，各种单据都先换成这个样子 */
export interface QuantityRow {
  /** 只有一行时可以不写 */
  name: string;
  unit: string;
  /** 这次最多能填多少，0 表示现在不能填；没有上限时不写 */
  max?: number;
  value: string;
  /** 填得不对时的说明 */
  error: string;
}

export interface QuantityGuide {
  /** 入库、出库、退料…… */
  verb: string;
  phase: number;
  /** 明细表所在的区 */
  area: string;
  /** 一行里填数量的框 */
  input?: string;
  rows: QuantityRow[];
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户说过其余的没有 */
  restSkipped?: boolean;
  /** 不写就是每一行都要填 */
  skipRest?: () => void;
}

export const countText = (value: number | string) => Number(value).toLocaleString('zh-CN');
const isBlank = (row: QuantityRow) => !Number(row.value) && !row.error;
const canFill = (row: QuantityRow) => row.max === undefined || row.max > 0;
export const isCounted = (row: QuantityRow) => Number(row.value) > 0 && !row.error;
export const countedText = (row: QuantityRow, verb: string) =>
  `${row.name || `这次${verb}`}：${countText(row.value)} ${row.unit}`;

function hintOf(row: QuantityRow, verb: string, optional: boolean) {
  if (row.error) return '改好按回车。';
  const limit = row.max === undefined ? '' : `最多能${verb} ${countText(row.max)} ${row.unit}。`;
  return `${limit}填完按回车。${optional && isBlank(row) ? '这次没有就空着，直接点有的那一行。' : ''}`;
}

/** 一行一行问这次多少；没有的可以一次跳过 */
export function quantitySteps(source: QuantityGuide): GuideStep[] {
  const { verb, phase, area, input = 'input', rows, line, restSkipped, skipRest } = source;
  const anyCounted = rows.some(isCounted);
  const optional = Boolean(skipRest) && rows.filter(canFill).length > 1;

  return fromRow(
    rows.map((row, index) => ({ row, index })),
    line
  )
    .filter(({ row }) => canFill(row) || row.error)
    .map(({ row, index }) => {
      const name = row.name && `「${row.name}」`;
      const blank = isBlank(row);
      return {
        key: `quantity:${index}`,
        phase,
        text: row.error ? `${name}填得不对：${row.error}。` : `${name}这次${verb}多少${row.unit}？`,
        tip: hintOf(row, verb, optional),
        target: () => tableRows(area)[index]?.querySelector(input)?.closest('.el-input'),
        done: isCounted(row) || Boolean(blank && restSkipped),
        hold: 'typing',
        autoFocus: true,
        action: skipRest && blank && anyCounted ? { label: '其余的没有，去提交', run: skipRest } : undefined
      };
    });
}

/** 同名的几行要带上规格才分得清 */
export function distinctNames<Row>(rows: Row[], nameOf: (row: Row) => string, detailOf: (row: Row) => string) {
  const names = rows.map(nameOf);
  return rows.map((row, index) => {
    const repeated = names.filter(name => name === names[index]).length > 1;
    return repeated ? `${names[index]} ${detailOf(row)}`.trim() : names[index]!;
  });
}

/** 上次提交没等到回话：只能核对，不能另交一次 */
export const pendingStep = (phase: number, target: GuideStep['target']): GuideStep => ({
  key: 'pending',
  phase,
  text: '上次提交还没收到回话，点「核对本次提交」再问一次。',
  tip: '不会重复登记。',
  target,
  done: false
});

/** 这张单现在办不了 */
export const blockedStep = (text: string, reason: string, changeDoc?: () => void): GuideStep => ({
  key: 'blocked',
  phase: 0,
  text,
  tip: reason,
  done: false,
  action: changeDoc && { label: '换一张单', run: changeDoc }
});
