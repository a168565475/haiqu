import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, firstInput, selectBox } from '@/components/guide/guide-targets';
import { blockedStep, countText, pendingStep } from '@/components/guide/quantity-steps';

/** 两种外发窗口（单张、合单）都公开的状态 */
export interface OutsourcingEntry {
  mode: string;
  busy: boolean;
  finished: boolean;
  pending: boolean;
  /** 现在办不了的原因 */
  blocked: string;
  /** 提交不成功的原因 */
  issue: string;
  /** 合单要先选颜色 */
  colors?: { label: string; count: number };
  /** 还没选的下拉框 */
  missing: string[];
  perLineSources: boolean;
  /** 填过数量没有 */
  filled: boolean;
  rows: Array<{ id: string; name: string; quantity: string; unit: string; missing: string; invalid: boolean }>;
}

export const outsourcingPhases = ['选外发单', '填数量', '核对提交'];

const area = '.plan-action-dialog';
const COUNTED = 'counted';
const QUANTITY = '本次';
const submitButton = find(`${area} .el-dialog__footer .el-button--primary`);

const nameOf = (input: Element) => input.getAttribute('aria-label') ?? '';
const inputs = () => [...document.querySelectorAll<HTMLInputElement>(`${area} input[aria-label]`)];
const wrongQuantity = () => {
  const wrong = inputs().find(input => nameOf(input).endsWith('本次数量') && /[^\d\s]/.test(input.value));
  return wrong?.closest('.el-input') ?? wrong;
};
/** 合单的几款可能有同名部位，名称前还可能带着产品名：找还没选的那一个 */
const emptySelect = (label: string) => () => {
  const boxes = inputs()
    .filter(input => nameOf(input) === label || nameOf(input).endsWith(` ${label}`))
    .map(input => input.closest('.el-select'));
  return boxes.find(box => box?.querySelector('.is-transparent')) ?? boxes[0];
};

const questions: Record<string, string> = {
  来源丝印厂: '裁片现在在哪家丝印厂？',
  实际来源库区: '从哪个库区拿的料？',
  入库仓库: '放进哪个仓？',
  入库库区: '放在哪个库区？'
};

/** 发料、收货的每一步，全部由窗口当前的内容推出 */
export function outsourcingSteps(entry: OutsourcingEntry, guide: GuideContext): GuideStep[] {
  const { colors, missing, rows, filled, issue, perLineSources } = entry;
  const sending = entry.mode === 'DISPATCH';
  if (entry.pending) return [pendingStep(2, submitButton)];
  if (entry.blocked) return [blockedStep('这张单现在办不了。', entry.blocked, guide.changeDoc)];

  const chooseColors: GuideStep[] = colors
    ? [
        {
          key: 'colors',
          phase: 1,
          text: sending ? '这次发哪几种颜色？' : '这次收回来的是哪几种颜色？',
          tip: `可以选好几种，已选 ${colors.count} 种。`,
          target: selectBox(colors.label, area),
          done: colors.count > 0,
          hold: 'choosing',
          action: colors.count ? { label: '选好了', run: guide.release } : undefined
        }
      ]
    : [];
  const counted = rows.filter(row => Number(row.quantity) > 0);
  const sourceTip = perLineSources && sending ? '不是从写着的地方拿的，就改右边的「来源」。' : '';
  return [
    ...chooseColors,
    ...missing.map(label => ({
      key: `field:${label}`,
      phase: 1,
      text: questions[label] ?? `先选${label}。`,
      target: selectBox(label, area),
      done: false
    })),
    {
      key: COUNTED,
      phase: 1,
      text: sending
        ? '这次发出去多少？一样一样点，填「本次」那一列。'
        : '这次收回来多少？一样一样点，填「本次」那一列。',
      tip: issue || `没有就空着。填完一个按回车到下一行。${sourceTip}`,
      target: find(`${area} .tube-detail-table-wrap`),
      reveal: firstInput(QUANTITY, area),
      done: filled && guide.settled.has(COUNTED),
      action: filled ? { label: '都填好了', run: () => guide.settle(COUNTED) } : undefined
    },
    ...rows
      .filter(row => row.invalid)
      .map<GuideStep>(row => ({
        key: `quantity:${row.id}`,
        phase: 1,
        text: `「${row.name}」只能填整数，比如 50。`,
        target: wrongQuantity,
        done: false,
        hold: 'typing'
      })),
    ...rows
      .filter(row => row.missing)
      .map(row => ({
        key: `place:${row.id}`,
        phase: 1,
        text: sending ? `「${row.name}」从哪里拿的？` : `「${row.name}」放在哪个库区？`,
        target: emptySelect(row.missing),
        done: false
      })),
    {
      key: 'submit',
      phase: 2,
      text: issue ? '还差一点才能提交。' : `核对一下，对了就点「${sending ? '确认材料发出' : '确认入库'}」。`,
      list: issue ? undefined : counted.map(row => `${row.name}：${countText(row.quantity)} ${row.unit}`),
      tip: issue || (sending ? '料交给加工厂了再点。' : '货点清楚了再点，点了就算进库存。'),
      target: submitButton,
      done: false
    }
  ];
}
