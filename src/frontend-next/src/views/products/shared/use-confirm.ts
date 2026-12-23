import { ref } from 'vue';
import { ElMessageBox } from 'element-plus';

/** 确认框开着时锁住页面其他操作；点取消返回 false */
export function useConfirm() {
  const confirming = ref(false);

  async function confirmAction(message: string, title: string, confirmButtonText: string) {
    confirming.value = true;
    try {
      await ElMessageBox.confirm(message, title, {
        confirmButtonText,
        cancelButtonText: '取消',
        type: 'warning',
        closeOnClickModal: false
      });
      return true;
    } catch (action) {
      if (action === 'cancel' || action === 'close') return false;
      throw action;
    } finally {
      confirming.value = false;
    }
  }

  return { confirming, confirmAction };
}
