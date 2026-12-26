import { ref } from 'vue';
import { changeReasonNeeded } from '@/api/bomChanges';
import type { ChangeReasonNeeded } from '@/api/bomChanges';

/** 确认过的 BOM 又改了：弹框列出改了什么，写完原因接着确认 */
export function useChangeReason() {
  const changeRequest = ref<ChangeReasonNeeded | null>(null);
  const changeReason = ref('');
  let settle: ((reason: string | null) => void) | undefined;

  function ask(request: ChangeReasonNeeded) {
    // 上次写过但没确认成功的，留着不用重写
    changeReason.value ||= request.suggested_reason;
    changeRequest.value = request;
    return new Promise<string | null>(resolve => {
      settle = resolve;
    });
  }

  function answerChangeReason(confirmed: boolean) {
    changeRequest.value = null;
    settle?.(confirmed ? changeReason.value.trim() : null);
    settle = undefined;
  }

  /** 先不带原因提交；后端说要写才弹框。返回 null 表示点了取消 */
  async function withChangeReason<T>(submit: (reason: string) => Promise<T>): Promise<T | null> {
    let result: T;
    try {
      result = await submit('');
    } catch (error) {
      const request = changeReasonNeeded(error);
      if (!request) throw error;
      const reason = await ask(request);
      if (reason === null) return null;
      result = await submit(reason);
    }
    changeReason.value = '';
    return result;
  }

  return { changeRequest, changeReason, answerChangeReason, withChangeReason };
}

export type ChangeReason = ReturnType<typeof useChangeReason>;
