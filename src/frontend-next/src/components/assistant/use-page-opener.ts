import { NavigationFailureType, isNavigationFailure, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { hasUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { requestGuide } from '@/components/guide/guide-request';
import { usePageTabsStore } from '@/stores/pageTabs';
import type { AssistantGuide } from '@/types/assistant';

/** 打开智能体给的页面。同一张表已经开着、填到一半时先问，不能把他填的冲掉 */
export function usePageOpener() {
  const router = useRouter();
  const tabs = usePageTabsStore();

  function unsavedTab(path: string) {
    const target = createPageTab(router.resolve(path));
    const existing = tabs.tabs.find(tab => tab.id === target?.id);
    return existing && hasUnsavedChanges(existing.id) ? existing : undefined;
  }

  async function chosenPath(path: string): Promise<string> {
    const existing = unsavedTab(path);
    if (!existing || existing.fullPath === path) return path;
    try {
      await ElMessageBox.confirm('这张表你已经填了一半，还没有保存。', '有未保存的内容', {
        type: 'warning',
        confirmButtonText: '接着填我的',
        cancelButtonText: '换成智能体填的',
        distinguishCancelAndClose: true
      });
      return existing.fullPath;
    } catch (action) {
      return action === 'cancel' ? path : '';
    }
  }

  return async (path: string, guide?: AssistantGuide) => {
    requestGuide();
    // 那一页有没保存的内容时只打开，不弹窗口打断他
    const unsaved = guide && unsavedTab(path);
    const chosen = unsaved ? unsaved.fullPath : await chosenPath(path);
    if (!chosen) return;
    const failure = await router.push(chosen);
    // 已经开着这一页也算打开了；被拦下来没打开的，不能在别的页面弹
    if (!guide || (failure && !isNavigationFailure(failure, NavigationFailureType.duplicated))) return;
    if (unsaved) ElMessage.warning('这一页还有没保存的内容，先处理好，再点页面上的“教我”开始。');
    else requestGuide({ path: router.resolve(path).path, key: guide.key, keyword: guide.keyword });
  };
}
