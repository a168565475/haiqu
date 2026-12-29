import type { GuideStep } from '@/hooks/use-step-guide';
import { canRemove } from './use-receipt-removal';
import type { RemovableReceipt } from './use-receipt-removal';

export interface RemoveState {
  /** 打开着的入库单；一次交了几个颜色的，每个颜色一张 */
  opened: RemovableReceipt[];
  /** 正在问要不要删 */
  asking: boolean;
  empty: boolean;
}

export const removePhases = ['找到那张单', '删掉'];
const find = (selector: string) => () => document.querySelector(selector);

/** 入库填错了：仓库还没收的可以删掉重填，收了的说清该找谁 */
export function removeSteps({ opened, asking, empty }: RemoveState, close: () => void): GuideStep[] {
  if (asking) {
    return [
      {
        key: 'confirm',
        phase: 1,
        text: '确定是这张，就点「删除」。',
        tip: '整张单都会删掉，删完重新填一张对的。',
        target: find('.el-message-box .el-button--primary'),
        done: false
      }
    ];
  }
  if (!opened.length) {
    return [
      {
        key: 'open',
        phase: 0,
        text: empty ? '这里没有入库记录。' : '找到填错的那张，点它后面的「查看」。',
        tip: empty ? '在上面换个条件找。' : '状态是「待入库」的才能删。单子多的话，在上面打任务单号找。',
        target: find(empty ? '.list-filters' : '.el-table'),
        done: false
      }
    ];
  }
  const removable = opened.filter(canRemove);
  if (removable.length) {
    return [
      {
        key: 'remove',
        phase: 1,
        text: removable.length > 1 ? '哪个颜色填错了，就点那一行的「删除」。' : '点「删除」。',
        target: find('[data-testid="remove-receipt"]'),
        done: false
      }
    ];
  }
  const received = opened.every(row => row.status !== 'PENDING');
  return [
    {
      key: 'stop',
      phase: 0,
      text: received ? '仓库已经收了这张单，车间删不了。' : '这张单不是你交的，你删不了。',
      tip: received ? '数量不对，请仓库核对以后处理。' : '请交单的人自己删，或者请仓库删。',
      done: false,
      action: { label: '知道了', run: close }
    }
  ];
}
