import { watch } from 'vue';
import type { Ref } from 'vue';
import { ElNotification } from 'element-plus';

/** 提交成功后说明接下来等什么，引导随之结束 */
export function useGuideFinish(submitted: Ref<boolean>, notice: { title: string; message: string }, close: () => void) {
  watch(
    submitted,
    done => {
      if (!done) return;
      // 提交后可能弹出详情窗口，提示要在它上面
      ElNotification.success({ ...notice, duration: 10000, zIndex: 4000, position: 'bottom-left' });
      close();
    },
    { flush: 'sync' }
  );
}

/** 光标离开输入框，引导就会去下一步 */
export const leaveField = () => (document.activeElement as HTMLElement | null)?.blur();
