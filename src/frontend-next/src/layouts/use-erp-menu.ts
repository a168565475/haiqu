import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { settingsMenu, sidebarMenuItems } from '@/config/sidebarMenu';
import type { MenuItem } from '@/config/sidebarMenu';
import { canOpenSystemSetting, systemSettings } from '@/config/systemSettings';
import { useAppStore } from '@/store/modules/app';
import { useThemeStore } from '@/store/modules/theme';
import { canOpenMenu, hasWorkshopOnlyPlanAccess } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import { PANEL_WIDTH, SIDER_COLLAPSED_WIDTH, SIDER_RAIL_WIDTH } from './constants';

export interface MenuSection {
  label: string;
  items: MenuItem[];
}

/** 甲方暂不使用的板块，只是不在菜单显示；权限、旧链接和别的单据里的入口都不受影响 */
const hiddenModules = new Set(['customer-management', 'sample-management']);

/** 车间里只看得到“外协收发”的是仓库的人，把它放到仓库下面，不单独出一个“车间” */
function movementsUnderWarehouse(modules: MenuItem[]): MenuItem[] {
  const workshop = modules.find(item => item.key === 'workshop-management');
  const warehouse = modules.find(item => item.key === 'warehouse-management');
  const only = workshop?.children?.length === 1 ? workshop.children[0] : undefined;
  if (!warehouse?.children || only?.key !== 'workshop-outsourcing-movements') return modules;
  const moved = { ...warehouse, children: [...warehouse.children, { ...only, section: '车间与委外' }] };
  return modules.filter(item => item !== workshop).map(item => (item === warehouse ? moved : item));
}

/** 当前账号能看到的模块；规则与旧前端侧边栏一致 */
export function visibleModules(auth: ReturnType<typeof useAuthStore>): MenuItem[] {
  const workshopOnly = hasWorkshopOnlyPlanAccess(auth);
  const canShow = (item: MenuItem) => {
    if (item.key === 'business-purchasing-management' && !auth.user?.business_purchasing_enabled) return false;
    if (workshopOnly && item.key === 'workshop-scheduling') return false;
    if (workshopOnly && item.key === 'warehouse-management' && !auth.hasPermission('inventory.receive_material')) {
      return false;
    }
    return canOpenMenu(item, auth);
  };

  const modules = sidebarMenuItems
    .filter(item => !hiddenModules.has(item.key) && canShow(item))
    .flatMap(item => {
      if (!item.children) return [item];
      const children = item.children.filter(canShow);
      return children.length ? [{ ...item, children }] : [];
    });
  return movementsUnderWarehouse(modules);
}

export function groupSections(items: MenuItem[] = []): MenuSection[] {
  const sections = new Map<string, MenuItem[]>();
  items.forEach(item => {
    const label = item.section ?? '';
    sections.set(label, [...(sections.get(label) ?? []), item]);
  });
  return Array.from(sections, ([label, children]) => ({ label, items: children }));
}

export function useErpMenu() {
  const route = useRoute();
  const auth = useAuthStore();
  const appStore = useAppStore();
  const themeStore = useThemeStore();

  const modules = computed(() => visibleModules(auth));
  const activeItemKey = computed(() => route.meta.activeMenu ?? '');
  const activeModuleKey = computed(
    () =>
      modules.value.find(
        item => item.key === activeItemKey.value || item.children?.some(child => child.key === activeItemKey.value)
      )?.key ?? ''
  );
  const showSettings = computed(() => systemSettings.some(entry => canOpenSystemSetting(auth, entry.key)));

  /** 当前打开的那一组：树形菜单里展开的、右侧子菜单里显示的，或弹出菜单里的；点模块不换页面 */
  const shownModuleKey = ref('');
  const shownModule = computed(() => modules.value.find(item => item.key === shownModuleKey.value));
  const sections = computed(() => groupSections(shownModule.value?.children));
  const hasChildren = computed(() => Boolean(shownModule.value?.children?.length));

  const layoutMode = computed(() => themeStore.layoutMode);
  const rail = computed(() => layoutMode.value === 'vertical-mix');
  /** 左侧混合布局的二级菜单：屏幕不够宽时点完就收回去，把宽度留给页面 */
  const collapsed = computed(() => (rail.value ? appStore.panelCollapse : appStore.siderCollapse));
  const toggleCollapse = () => (rail.value ? appStore.togglePanelCollapse() : appStore.toggleSiderCollapse());
  /** 子菜单固定占一栏 */
  const childMenuDocked = computed(() => layoutMode.value.endsWith('-mix') && !collapsed.value && hasChildren.value);
  const flyoutOpen = ref(false);
  const flyoutVisible = computed(
    () => layoutMode.value.startsWith('vertical') && collapsed.value && flyoutOpen.value && hasChildren.value
  );

  const siderVisible = computed(() => layoutMode.value.startsWith('vertical') || childMenuDocked.value);
  const siderWidth = computed(() => {
    if (rail.value) return SIDER_RAIL_WIDTH + (childMenuDocked.value ? PANEL_WIDTH : 0);
    return layoutMode.value === 'vertical' && collapsed.value ? SIDER_COLLAPSED_WIDTH : themeStore.siderWidth;
  });

  function resetToActiveModule() {
    flyoutOpen.value = false;
    shownModuleKey.value = activeModuleKey.value;
  }

  /** 点了二级菜单里的页面：只收起弹出的菜单。显示哪一组等新页面打开后再跟着换，提前换会闪回原来那组 */
  function hideFlyout() {
    flyoutOpen.value = false;
  }

  function selectModule(key: string) {
    if (layoutMode.value === 'horizontal-mix' && collapsed.value) appStore.toggleSiderCollapse();
    if (!collapsed.value) {
      const folding = layoutMode.value === 'vertical' && shownModuleKey.value === key;
      shownModuleKey.value = folding ? '' : key;
      return;
    }
    if (flyoutOpen.value && shownModuleKey.value === key) {
      resetToActiveModule();
      return;
    }
    shownModuleKey.value = key;
    flyoutOpen.value = true;
  }

  watch([() => route.path, activeModuleKey, collapsed, layoutMode], resetToActiveModule, { immediate: true });

  return {
    modules,
    settingsMenu,
    showSettings,
    activeItemKey,
    activeModuleKey,
    shownModule,
    sections,
    layoutMode,
    collapsed,
    childMenuDocked,
    flyoutVisible,
    siderVisible,
    siderWidth,
    selectModule,
    resetToActiveModule,
    hideFlyout,
    toggleCollapse
  };
}

export type ErpMenu = ReturnType<typeof useErpMenu>;
