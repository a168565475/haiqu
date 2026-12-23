import { ElMessageBox } from 'element-plus';

export interface ReasonQuestion {
  message: string;
  title: string;
  confirmText: string;
  warning?: boolean;
}

/** 停用、归档前要求填写原因；取消时返回 undefined */
export async function askReason(question: ReasonQuestion) {
  try {
    const answer = await ElMessageBox.prompt(question.message, question.title, {
      confirmButtonText: question.confirmText,
      cancelButtonText: '取消',
      type: question.warning ? 'warning' : '',
      inputValidator: value => Boolean(value?.trim()) || '原因不能为空'
    });
    return answer.value.trim();
  } catch (action) {
    if (action === 'cancel' || action === 'close') return undefined;
    throw action;
  }
}

/** 确认框点了取消返回 false，其他异常照常抛出 */
export async function confirmed(question: Promise<unknown>) {
  try {
    await question;
    return true;
  } catch (action) {
    if (action === 'cancel' || action === 'close') return false;
    throw action;
  }
}
