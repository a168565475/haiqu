import { createPinia, setActivePinia } from 'pinia';
import { ElNotification } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { router } from '@/router';
import { isHalfFilled } from '@/hooks/use-unsaved-changes';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import { useRecordRefresh } from './use-record-refresh';

vi.mock('element-plus', async original => ({
  ...(await original<typeof import('element-plus')>()),
  ElNotification: vi.fn(() => ({ close: vi.fn() }))
}));
vi.mock('@/hooks/use-unsaved-changes', async original => ({
  ...(await original<typeof import('@/hooks/use-unsaved-changes')>()),
  isHalfFilled: vi.fn(() => false)
}));

const task = { type: 'PRODUCTION_TASK', id: 'a1', path: '/production-tasks/a1', title: 'HT90001' };
/** 用真的路由，路由名和参数名改了这里会报错 */
const open = (...paths: string[]) => {
  const store = usePageTabsStore();
  store.tabs = paths.map(path => createPageTab(router.resolve(path) as never)!);
  return () => store.tabs.map(tab => tab.entryVersion ?? 0);
};

describe('办完后刷新开着的页面', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setActivePinia(createPinia());
  });

  it('只刷新这张单和会显示它的列表', () => {
    const versions = open(
      '/production-tasks/a1',
      '/production-tasks/b2',
      '/production-tasks',
      '/workshop/plans/metalworking',
      '/purchase-orders'
    );
    useRecordRefresh()([task]);
    expect(versions()).toEqual([1, 0, 1, 1, 0]);
    expect(ElNotification).not.toHaveBeenCalled();
  });

  it('填了一半的不强刷，点了提示才刷', () => {
    const versions = open('/production-tasks/a1/edit');
    vi.mocked(isHalfFilled).mockReturnValueOnce(true);
    useRecordRefresh()([task]);
    expect(versions()).toEqual([0]);
    const [options] = vi.mocked(ElNotification).mock.calls[0] as unknown as [{ title: string; onClick: () => void }];
    expect(options.title).toContain('HT90001');
    options.onClick();
    expect(versions()).toEqual([1]);
  });

  it('厂长安排的工作：刷新这项工作和“我的工作”', () => {
    const versions = open('/factory-work/w1', '/factory-work/w2', '/factory-work', '/production-tasks');
    useRecordRefresh()([{ type: 'FACTORY_WORK', id: 'w1', path: '/factory-work/w1', title: '盘点 A 区圆管' }]);
    expect(versions()).toEqual([1, 0, 1, 0]);
  });

  it('没登记的单据类型不影响任何页面', () => {
    const versions = open('/production-tasks/a1');
    useRecordRefresh()([{ ...task, type: 'OTHER' }]);
    expect(versions()).toEqual([0]);
  });
});
