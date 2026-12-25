import { NavigationFailureType, createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessage, ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { hasUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import { guideRequested } from '@/components/guide/guide-request';
import { usePageOpener } from './use-page-opener';

const router = vi.hoisted(() => ({ push: vi.fn(), resolve: vi.fn() }));
vi.mock('vue-router', async original => ({ ...(await original<object>()), useRouter: () => router }));
vi.mock('@/hooks/use-unsaved-changes');

const resolve = (fullPath: string) => ({
  name: 'material-issue-new',
  path: '/workshop/material-issues/new',
  fullPath,
  params: {},
  query: Object.fromEntries(new URLSearchParams(fullPath.split('?')[1])),
  meta: { layout: 'erp' }
});
const mine = '/workshop/material-issues/new?production_task_id=1&plan_category=METAL';
const filled = `${mine}&assistant_draft=d1`;

describe('打开智能体给的页面', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    setActivePinia(createPinia());
    router.resolve.mockImplementation(resolve);
    usePageTabsStore().tabs = [createPageTab(resolve(mine))!];
  });

  it('同一张表没填过，直接打开', async () => {
    await usePageOpener()(filled);
    expect(router.push).toHaveBeenCalledWith(filled);
  });

  it('填了一半先问，接着填自己的就回到原来那张', async () => {
    vi.mocked(hasUnsavedChanges).mockReturnValue(true);
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await usePageOpener()(filled);
    expect(router.push).toHaveBeenCalledExactlyOnceWith(mine);
  });

  it('选了换掉才换，关掉提问就哪也不去', async () => {
    vi.mocked(hasUnsavedChanges).mockReturnValue(true);
    const ask = vi.spyOn(ElMessageBox, 'confirm');
    ask.mockRejectedValueOnce('close');
    await usePageOpener()(filled);
    expect(router.push).not.toHaveBeenCalled();
    ask.mockRejectedValueOnce('cancel');
    await usePageOpener()(filled);
    expect(router.push).toHaveBeenCalledWith(filled);
  });

  const receiving = { name: '收货', key: 'receiving', keyword: 'HT1' };
  const inbound = '/purchase-inbound';
  const open = (fullPath: string) => ({ ...resolve(fullPath), name: 'purchase-inbounds', path: inbound });

  it('说要办事的，打开以后才要求引导；只是打开的不要求', async () => {
    router.resolve.mockImplementation(open);
    router.push.mockImplementation(async () => {
      expect(guideRequested()).toBeUndefined();
    });
    await usePageOpener()(inbound, receiving);
    expect(guideRequested()).toEqual({ path: inbound, key: 'receiving', keyword: 'HT1' });
    await usePageOpener()(inbound);
    expect(guideRequested()).toBeUndefined();
  });

  it('已经开着这一页照样弹；页面没打开成就不弹', async () => {
    router.resolve.mockImplementation(open);
    const failed = (type: NavigationFailureType) => Object.assign(new Error('x'), { type });
    const navigation = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: {} }] });
    await navigation.push('/');
    router.push.mockResolvedValue(await navigation.push('/'));
    await usePageOpener()(inbound, receiving);
    expect(guideRequested()?.key).toBe('receiving');
    router.push.mockResolvedValue(failed(NavigationFailureType.aborted));
    await usePageOpener()(inbound, receiving);
    expect(guideRequested()).toBeUndefined();
  });

  it('那一页有没保存的内容时回到原样，不弹窗口', async () => {
    router.resolve.mockImplementation(open);
    usePageTabsStore().tabs = [createPageTab(open(`${inbound}?q=HT9`))!];
    vi.mocked(hasUnsavedChanges).mockReturnValue(true);
    const warn = vi.spyOn(ElMessage, 'warning');
    await usePageOpener()(inbound, receiving);
    expect(router.push).toHaveBeenCalledExactlyOnceWith(`${inbound}?q=HT9`);
    expect(guideRequested()).toBeUndefined();
    expect(warn).toHaveBeenCalledOnce();
  });
});
