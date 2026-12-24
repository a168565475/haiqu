import { useRouter } from 'vue-router';
import { ElMessageBox } from 'element-plus';
import { hasUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';

/** 打开智能体给的页面。同一张表已经开着、填到一半时先问，不能把他填的冲掉 */
export function usePageOpener() {
  const router = useRouter();
  const tabs = usePageTabsStore();

  async function chosenPath(path: string): Promise<string> {
    const target = createPageTab(router.resolve(path));
    const existing = tabs.tabs.find(tab => tab.id === target?.id);
    if (!existing || existing.fullPath === path || !hasUnsavedChanges(existing.id)) return path;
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

  return async (path: string) => {
    const chosen = await chosenPath(path);
    if (chosen) await router.push(chosen);
  };
}
