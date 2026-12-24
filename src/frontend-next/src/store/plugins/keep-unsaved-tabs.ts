import { ElMessageBox } from 'element-plus';
import { hasUnsavedChanges, isHalfFilled } from '@/hooks/use-unsaved-changes';
import { MAX_PAGE_TABS, createPageTab, startsNewEntry } from '@/utils/pageTabs';
import type { PageTab, PageTabRoute } from '@/utils/pageTabs';
import type { usePageTabsStore } from '@/stores/pageTabs';

type TabsStore = ReturnType<typeof usePageTabsStore>;

/** 超过上限时从最早的开始移除，跳过固定页签、当前页签和填到一半的页签 */
export function trimTabs(tabs: readonly PageTab[], currentId: string, halfFilled: (id: string) => boolean): PageTab[] {
  const kept = [...tabs];
  while (kept.length > MAX_PAGE_TABS) {
    const index = kept.findIndex(tab => !tab.pinned && tab.id !== currentId && !halfFilled(tab.id));
    if (index < 0) break;
    kept.splice(index, 1);
  }
  return kept;
}

async function askToRestart(store: TabsStore, tabId: string) {
  try {
    await ElMessageBox.confirm('上次填的内容还没保存，要接着填吗？', '有未保存的内容', {
      type: 'warning',
      confirmButtonText: '接着填',
      cancelButtonText: '重新填写',
      distinguishCancelAndClose: true
    });
  } catch (action) {
    const tab = store.tabs.find(item => item.id === tabId);
    if (action === 'cancel' && tab) tab.entryVersion = (tab.entryVersion ?? 0) + 1;
  }
}

/** 页签规则沿用公共代码，这里只补一条：填到一半的内容不能悄悄丢掉 */
export function keepUnsavedTabs(store: TabsStore) {
  const record = store.recordRoute.bind(store);

  store.recordRoute = (route: PageTabRoute) => {
    const current = createPageTab(route);
    const before = [...store.tabs];
    const existing = before.find(tab => tab.id === current?.id);
    const version = existing?.entryVersion;
    const reopened =
      existing && existing.fullPath === current?.fullPath && !store.navigating && startsNewEntry(route.name);
    const unfinished = Boolean(reopened && hasUnsavedChanges(existing.id));

    record(route);
    if (!current || !store.accountId) return;

    if (unfinished) {
      const tab = store.tabs.find(item => item.id === current.id);
      if (tab) tab.entryVersion = version;
      askToRestart(store, current.id);
      return;
    }

    const evicted = before.filter(tab => !store.tabs.some(item => item.id === tab.id));
    if (!evicted.some(tab => isHalfFilled(tab.id))) return;
    const latest = new Map(store.tabs.map(tab => [tab.id, tab]));
    const all = before.map(tab => latest.get(tab.id) ?? tab);
    if (!existing) all.push(...store.tabs.filter(tab => tab.id === current.id));
    store.tabs = trimTabs(all, current.id, isHalfFilled);
    store.persist();
  };
}
