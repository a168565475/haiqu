import { flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MAX_PAGE_TABS, createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import { keepUnsavedTabs } from './keep-unsaved-tabs';

const unsaved = vi.hoisted(() => new Set<string>());
const drafts = vi.hoisted(() => new Set<string>());
vi.mock('@/hooks/use-unsaved-changes', () => ({
  hasUnsavedChanges: (id: string) => unsaved.has(id),
  isHalfFilled: (id: string) => unsaved.has(id) || drafts.has(id)
}));

const page = (name: string) => ({
  name,
  path: `/${name}`,
  fullPath: `/${name}`,
  params: {},
  query: {},
  meta: { layout: 'erp', breadcrumbs: [{ label: name }] }
});
/** 垫在最前面的普通页签，把总数补到刚好满 */
const fillers = Array.from({ length: MAX_PAGE_TABS - 5 }, (_, index) => `z${index}`);
const idOf = (name: string) => createPageTab(page(name))!.id;

describe('页签不挤掉填到一半的内容', () => {
  let store: ReturnType<typeof usePageTabsStore>;
  const names = () => store.tabs.map(tab => tab.fullPath.slice(1));

  beforeEach(() => {
    unsaved.clear();
    drafts.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
    setActivePinia(createPinia());
    store = usePageTabsStore();
    keepUnsavedTabs(store);
    store.accountId = '1';
    ['home', 'a', 'form-new', 'c', 'd', ...fillers].forEach(name => store.recordRoute(page(name)));
  });

  it('都没有未保存内容时，仍按原来的顺序移除最早的', () => {
    store.recordRoute(page('e'));
    expect(names()).toEqual(['home', 'form-new', 'c', 'd', ...fillers, 'e']);
  });

  it('跳过填到一半的页签，改为移除下一个', () => {
    store.recordRoute(page('e'));
    unsaved.add(idOf('form-new'));
    store.recordRoute(page('f'));
    expect(names()).toEqual(['home', 'form-new', 'd', ...fillers, 'e', 'f']);
    expect(sessionStorage.getItem('haiqu:page-tabs:v1:1')).toContain('/form-new');
  });

  it('内容已自动存草稿的填写页，也不会被挤掉', () => {
    drafts.add(idOf('a'));
    store.recordRoute(page('e'));
    expect(names()).toEqual(['home', 'a', 'c', 'd', ...fillers, 'e']);
  });

  it('全都没保存时宁可多开一个，也不丢内容', () => {
    ['a', 'form-new', 'c', 'd', ...fillers].forEach(name => unsaved.add(idOf(name)));
    store.recordRoute(page('e'));
    expect(names()).toEqual(['home', 'a', 'form-new', 'c', 'd', ...fillers, 'e']);
    unsaved.clear();
    store.recordRoute(page('f'));
    expect(names()).toHaveLength(MAX_PAGE_TABS);
  });

  it('再点一次新建入口时先问，选“接着填”保留，选“重新填写”才清空', async () => {
    const tab = () => store.tabs.find(item => item.id === idOf('form-new'))!;
    const ask = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValueOnce('confirm' as never);
    unsaved.add(idOf('form-new'));
    store.recordRoute(page('form-new'));
    await flushPromises();
    expect(ask).toHaveBeenCalledOnce();
    expect(tab().entryVersion ?? 0).toBe(0);
    ask.mockRejectedValueOnce('close');
    store.recordRoute(page('form-new'));
    await flushPromises();
    expect(tab().entryVersion ?? 0).toBe(0);
    ask.mockRejectedValueOnce('cancel');
    store.recordRoute(page('form-new'));
    await flushPromises();
    expect(tab().entryVersion).toBe(1);
    unsaved.clear();
    store.recordRoute(page('form-new'));
    expect(tab().entryVersion).toBe(2);
    expect(ask).toHaveBeenCalledTimes(3);
  });
});
