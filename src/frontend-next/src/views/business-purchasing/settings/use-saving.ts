import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { bizError } from '../shared/biz-access';

/** 存一次：正在存时不重复提交，结果用一句话告诉他 */
export function useSaving() {
  const saving = ref(false);
  async function run(action: () => Promise<unknown>, done: string) {
    if (saving.value) return false;
    saving.value = true;
    try {
      await action();
      ElMessage.success(done);
      return true;
    } catch (error) {
      ElMessage.error(bizError(error, '保存失败，请重试。'));
      return false;
    } finally {
      saving.value = false;
    }
  }
  return { saving, run };
}
