import { createPinia, setActivePinia } from 'pinia';
import { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { hasUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import { usePageOpener } from './use-page-opener';

const router = vi.hoisted(() => ({ push: vi.fn(), resolve: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => router }));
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
});
