import { ElMessage, ElMessageBox } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';

export const USEFUL_NOTE = '这一问去掉名字和单号后，可能给管理员当例子看';

/** 这一问有用。点了才允许把去掉名字和单号的问法给管理员当例子，所以当场说清楚；再点一次取消 */
export function useUseful() {
  const assistant = useAssistantStore();

  return async (turn: { id: string; useful: boolean | null }) => {
    const useful = !turn.useful;
    try {
      await assistant.markUseful(turn.id, useful);
      if (useful) {
        ElMessage.success({ message: `已标记有用。${USEFUL_NOTE}，再点一次取消。`, duration: 6000 });
      }
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '没有标记成功，请再试一次。' }));
    }
  };
}

/** 说这一问答得不对，或者确认卡备得不对：都进管理员的同一份清单，再点一次取消 */
export function useReport() {
  const assistant = useAssistantStore();

  return async (turn: { id: string; reported: boolean }, card = '') => {
    let note = '';
    if (!turn.reported) {
      try {
        const result = await ElMessageBox.prompt(
          '哪里不对？管理员会看到这一问和回答。',
          card ? '备得不对' : '答得不对',
          {
            inputPlaceholder: '可不写',
            inputType: 'textarea',
            confirmButtonText: '提交',
            cancelButtonText: '取消',
            inputValidator: value => (value ?? '').length <= 400 || '请控制在 400 字以内'
          }
        );
        note = [card && `备得不对（${card}）`, result.value ?? ''].filter(Boolean).join('：');
      } catch {
        return;
      }
    }
    try {
      await assistant.report(turn.id, !turn.reported, note);
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '没有提交成功，请再试一次。' }));
    }
  };
}
