import { ref } from 'vue';
import { createClientUuid } from '@/utils/clientUuid';
import { exceedsPartyLimit } from '../supplierLedgerDisplay';
import { httpStatus, isUncertain, loadMessage } from './request-error';

interface SubmitOptions<Request extends object> {
  /** 检查并组成要提交的内容；不合要求时返回提示文字 */
  prepare: () => Request | string;
  send: (request: Request, key: string) => Promise<void>;
  /** 选项还没读完时不能提交 */
  waiting: () => boolean;
  /** 遇到这些状态要先刷新选项再提交 */
  conflicts: number[];
  uncertainText: string;
  failText: string;
}

/**
 * 付款、抵账、付款申请的提交：每次提交带幂等键。
 * 结果不明时锁住窗口，只能用原内容、原键重试，不会重复记一笔。
 */
export function useIdempotentSubmit<Request extends object>(options: SubmitOptions<Request>) {
  const busy = ref(false);
  const uncertain = ref(false);
  const refreshRequired = ref(false);
  const error = ref('');
  let submitted: { request: Request; key: string } | undefined;

  function prepared() {
    if (submitted) return submitted;
    const request = options.prepare();
    if (typeof request === 'string') {
      error.value = request;
      return undefined;
    }
    submitted = { request, key: createClientUuid() };
    return submitted;
  }

  async function save() {
    if (busy.value || options.waiting() || refreshRequired.value) return;
    error.value = '';
    const current = prepared();
    if (!current) return;
    busy.value = true;
    try {
      await options.send(current.request, current.key);
    } catch (cause) {
      uncertain.value = isUncertain(cause);
      // 超出单位净额只需改小金额，不必刷新并丢掉已选单据
      refreshRequired.value = options.conflicts.includes(httpStatus(cause) ?? 0) && !exceedsPartyLimit(cause);
      if (!uncertain.value) submitted = undefined;
      error.value = uncertain.value ? options.uncertainText : loadMessage(cause, options.failText);
    } finally {
      busy.value = false;
    }
  }

  return { busy, uncertain, refreshRequired, error, save };
}
