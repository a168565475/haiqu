import type { ReceiptAccountDraft, ReceiptType, ReceiptUpload } from '@/types/financeReceipts';
import type { FinanceStatement } from '@/types/financeStatements';
import { receiptCents } from '../../receiptAmounts';

export interface ReceiptDraft {
  receiptType: ReceiptType;
  taskId?: string;
  statement: FinanceStatement | null;
  accountLines: ReceiptAccountDraft[];
  uploads: ReceiptUpload[];
  uploadPending: boolean;
  /** 到账合计；有金额填错时为空 */
  cash: string | null;
  /** 登记后的可用订金 */
  afterDeposit: string;
  goodsValid: boolean;
}

function checkSource({ statement, taskId, uploadPending, uploads }: ReceiptDraft) {
  if (!statement || !taskId || statement.production_task_id !== taskId) return '请选择生产任务及其一张有效对账单。';
  if (uploadPending) return '请先重试原上传，确认水单状态。';
  if (uploads.some(item => item.status !== 'UNBOUND')) return '存在待清理或不可绑定水单，请先处理。';
  return '';
}

function checkLine(line: ReceiptAccountDraft, position: number) {
  const amount = receiptCents(line.cash_amount);
  if (amount === null || amount <= 0n) return `第 ${position} 行实际到账须大于零，最多两位小数。`;
  if (receiptCents(line.fee_amount) === null) return `第 ${position} 行手续费格式不正确。`;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(line.received_on)) return `请填写第 ${position} 行到账日期。`;
  return '';
}

function checkDeposit({ accountLines, afterDeposit, statement }: ReceiptDraft) {
  if (!accountLines.length) return '订金必须有实际到账。';
  const after = receiptCents(afterDeposit);
  const outstanding = receiptCents(statement!.outstanding_amount);
  if (after === null || outstanding === null || after > outstanding) {
    return '已有未用订金与本笔订金超过当前未付，请核对实际收款。';
  }
  return '';
}

/** 保存前检查，按填写顺序返回第一个问题；没有问题返回空 */
export function checkReceipt(draft: ReceiptDraft) {
  const problem =
    checkSource(draft) ||
    draft.accountLines.map((line, index) => checkLine(line, index + 1)).find(Boolean) ||
    ((receiptCents(draft.cash || '') || 0n) > 0n && !draft.uploads.length ? '有新到账必须上传水单。' : '');
  if (problem) return problem;
  if (draft.receiptType === 'DEPOSIT') return checkDeposit(draft);
  return draft.goodsValid ? '' : '请核对货款到账、订金核销金额、折让及水单。';
}

/** 服务端字段错误可能是平铺的，也可能按行嵌套，统一成 account_lines.1.cash_amount 这样的键 */
export function flattenFieldErrors(value: unknown, path = ''): Record<string, string> {
  if (typeof value === 'string') return { [path]: value };
  if (Array.isArray(value) && value.every(item => typeof item === 'string')) return { [path]: value.join('；') };
  if (!value || typeof value !== 'object') return {};
  return Object.assign(
    {},
    ...Object.entries(value).map(([key, item]) => flattenFieldErrors(item, path ? `${path}.${key}` : key))
  );
}

/** 到账行改动后，只清掉改过的那个字段的错误 */
export function keepLineErrors(
  errors: Record<string, string>,
  next: ReceiptAccountDraft[],
  previous: ReceiptAccountDraft[]
) {
  const unchanged = ([path]: [string, string]) => {
    if (path === 'account_lines') return false;
    const match = /^account_lines\.(\d+)(?:\.(\w+))?$/.exec(path);
    if (!match) return true;
    const before = previous[Number(match[1])];
    const after = next[Number(match[1])];
    const sameAccount =
      before &&
      after &&
      before.key === after.key &&
      before.account_id === after.account_id &&
      before.account_etag === after.account_etag;
    if (!sameAccount) return false;
    const field = match[2] as keyof ReceiptAccountDraft | undefined;
    return field ? before[field] === after[field] : before === after;
  };
  return Object.fromEntries(Object.entries(errors).filter(unchanged));
}
