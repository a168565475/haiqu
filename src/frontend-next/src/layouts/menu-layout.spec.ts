import { nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useThemeStore } from '@/store/modules/theme';
import ChildPanel from './modules/global-menu/child-panel.vue';
import { useErpMenu } from './use-erp-menu';
import type { ErpMenu } from './use-erp-menu';

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true, moduleCan: () => true })
}));

const page = { template: '<i />' };

async function setup(width: number, mode: 'vertical-mix' | 'horizontal-mix' | 'vertical' = 'vertical-mix') {
  window.innerWidth = width;
  setActivePinia(createPinia());
  useThemeStore().layoutMode = mode;
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/a', component: page, meta: { activeMenu: 'production-tasks' } },
      { path: '/b', component: page, meta: { activeMenu: 'production-tasks' } },
      { path: '/workshop', component: page, meta: { activeMenu: 'workshop-scheduling' } }
    ]
  });
  await router.push('/a');
  let menu!: ErpMenu;
  mount(
    {
      setup() {
        menu = useErpMenu();
        return () => null;
      }
    },
    { global: { plugins: [router] } }
  );
  return { menu, router };
}

beforeEach(() => localStorage.clear());

describe('左侧菜单混合布局', () => {
  it('笔记本宽度：二级菜单点开才出现，打开页面后收回，不占页面宽度', async () => {
    const { menu, router } = await setup(1728);
    const { width } = { width: menu.siderWidth.value };
    expect(menu.childMenuDocked.value).toBe(false);
    menu.selectModule('production-management');
    expect(menu.flyoutVisible.value).toBe(true);
    expect(menu.siderWidth.value).toBe(width);
    await router.push('/b');
    await nextTick();
    expect(menu.flyoutVisible.value).toBe(false);
  });

  it('1920 的显示器：二级菜单一直展开', async () => {
    const { menu } = await setup(1920);
    menu.selectModule('production-management');
    expect(menu.childMenuDocked.value).toBe(true);
    expect(menu.flyoutVisible.value).toBe(false);
  });

  it('自己点了展开就一直展开，刷新后仍记得，也不影响左侧菜单布局', async () => {
    const { menu } = await setup(1728);
    menu.toggleCollapse();
    expect(menu.collapsed.value).toBe(false);
    expect((await setup(1728)).menu.collapsed.value).toBe(false);
    localStorage.clear();
    expect((await setup(1728, 'vertical')).menu.collapsed.value).toBe(false);
  });
});

describe('点二级菜单时不闪回原来的分组', () => {
  const clickFirstPage = async (menu: ErpMenu) => {
    const panel = mount(ChildPanel, {
      props: { menu },
      global: {
        stubs: { RouterLink: { template: '<a><slot /></a>' }, SimpleScrollbar: { template: '<div><slot /></div>' } }
      }
    });
    await panel.get('.menu-link').trigger('click');
    await nextTick();
    return panel;
  };

  it('固定显示时：新页面打开前一直是刚点的分组，打开后跟着页面走', async () => {
    const { menu, router } = await setup(1920);
    menu.selectModule('workshop-management');
    const panel = await clickFirstPage(menu);
    expect(menu.activeModuleKey.value).toBe('production-management');
    expect(menu.shownModule.value?.key).toBe('workshop-management');
    expect(panel.get('h2').text()).toBe(menu.shownModule.value?.label);
    await router.push('/workshop');
    await nextTick();
    expect(menu.shownModule.value?.key).toBe('workshop-management');
  });

  it('弹出显示时：点了就收起', async () => {
    const { menu } = await setup(1728);
    menu.selectModule('workshop-management');
    expect(menu.flyoutVisible.value).toBe(true);
    await clickFirstPage(menu);
    expect(menu.flyoutVisible.value).toBe(false);
  });
});
