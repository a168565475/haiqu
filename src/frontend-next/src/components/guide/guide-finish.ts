import { toValue, watch } from 'vue';
import type { WatchSource } from 'vue';
import { ElNotification } from 'element-plus';
import { layers } from '@/theme/layers';

export interface GuideNotice {
  title: string;
  message: string;
}

/** 提交成功后说明接下来等什么，引导随之结束 */
export function useGuideFinish(
  submitted: WatchSource<boolean>,
  notice: GuideNotice | (() => GuideNotice),
  close: () => void
) {
  // 提交成功的同时窗口可能就关了，要赶在引导被收走之前说
  watch(
    submitted,
    done => {
      if (!done) return;
      // 提交后可能弹出详情窗口，提示要在它上面
      ElNotification.success({ ...toValue(notice), duration: 10000, zIndex: layers.guide, position: 'bottom-left' });
      close();
    },
    { flush: 'sync' }
  );
}

/** 光标离开输入框，引导就会去下一步 */
export const leaveField = () => (document.activeElement as HTMLElement | null)?.blur();
