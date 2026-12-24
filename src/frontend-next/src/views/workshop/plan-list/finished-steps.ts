import type { GuideStep } from '@/hooks/use-step-guide';
import type { AssemblyPreview } from '@/types/finishedReceipts';
import {
  isReceived,
  receiptBlockedStep,
  receiptPendingStep,
  receiptQuantitySteps,
  receivedText
} from '../guide/receipt-quantity';
import type { ReceiptGuideRow } from '../guide/receipt-quantity';

/** 成品入库窗口公开的状态 */
export interface FinishedReceipt {
  preview?: AssemblyPreview;
  rows: AssemblyPreview[];
  quantities: Record<string, string>;
  date: string;
  pending: unknown;
  loading: boolean;
  saving: boolean;
  error: string;
  storageBlocked: boolean;
  unavailable: (row: AssemblyPreview) => string;
  quantityError: (row: AssemblyPreview) => string;
}

export interface FinishedGuideState {
  line: number;
  restSkipped: boolean;
}

export interface FinishedGuideActions {
  skipRest: () => void;
  changeTask: () => void;
}

export const finishedPhases = ['选任务单', '填数量', '核对提交'];
export const finishedArea = '.assembly-receipt-content';

const submitButton = () => document.querySelector('[data-testid="submit-finished-receipt"]');

/** 窗口里写的是简短原因，这里说清楚该怎么办 */
const reasons: Record<string, string> = {
  待完善报工: '装配的工价还没定好。工价定好、批准，再报工，才能入库。',
  待报工: '装配还没报工，或者有工序没报。每道工序都报了，才能入库。',
  已足量登记: '这张单的成品都入过库了，不用再入。',
  暂无可入: '报了工的都入过库了。再做好了，先报工，再来入库。'
};

function deadEnd(receipt: FinishedReceipt) {
  if (receipt.storageBlocked || !receipt.preview) return receipt.error || '入库资料没有读出来，请重新打开。';
  if (receipt.rows.some(row => row.remaining_receivable > 0)) return '';
  return [...new Set(receipt.rows.map(receipt.unavailable))].map(reason => reasons[reason] ?? reason).join('');
}

function guideRows({ rows, quantities, quantityError }: FinishedReceipt): ReceiptGuideRow[] {
  return rows.map(row => ({
    name: rows.length > 1 ? row.actual_color || row.product_name : '',
    unit: row.unit_name,
    max: row.remaining_receivable,
    value: quantities[row.schedule_product_id] ?? '',
    error: quantityError(row).replace(/。$/, '')
  }));
}

/** 成品入库的每一步，全部由窗口当前的内容推出 */
export function finishedSteps(
  receipt: FinishedReceipt,
  state: FinishedGuideState,
  actions: FinishedGuideActions
): GuideStep[] {
  if (receipt.pending) return [receiptPendingStep(2, submitButton)];
  const reason = deadEnd(receipt);
  if (reason) return [receiptBlockedStep(reason, actions.changeTask)];
  const rows = guideRows(receipt);
  return [
    ...receiptQuantitySteps({ phase: 1, area: finishedArea, rows, ...state, skipRest: actions.skipRest }),
    {
      key: 'submit',
      phase: 2,
      text: '核对一下，对了就点「提交」。',
      list: rows.filter(isReceived).map(receivedText),
      tip: receipt.error || `入库日期 ${receipt.date}。`,
      target: submitButton,
      done: false
    }
  ];
}
