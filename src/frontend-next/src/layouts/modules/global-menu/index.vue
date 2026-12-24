<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { onClickOutside, onKeyStroke } from '@vueuse/core';
import { ArrowDown } from '@element-plus/icons-vue';
import { SimpleScrollbar } from '@sa/materials';
import { useThemeStore } from '@/store/modules/theme';
import { vGlassSpotlight } from '@/directives/glassSpotlight';
import { PANEL_WIDTH, SIDER_RAIL_WIDTH } from '../../constants';
import type { ErpMenu } from '../../use-erp-menu';
import BrandLogo from './brand-logo.vue';
import ChildPanel from './child-panel.vue';
import MenuLinks from './menu-links.vue';
import { moduleIcon } from './module-icons';
import TodoDot from './todo-dot.vue';

const props = defineProps<{ menu: ErpMenu }>();
const {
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
  flyoutVisible
} = props.menu;

const themeStore = useThemeStore();
/** 混合布局：一级菜单是图标加文字的窄栏，子菜单在旁边 */
const rail = computed(() => layoutMode.value === 'vertical-mix');
const tree = computed(() => !rail.value && !collapsed.value);
const iconOnly = computed(() => !rail.value && collapsed.value);

const root = ref<HTMLElement>();
const flyout = ref<HTMLElement>();

const isOpen = (key: string) =>
  shownModule.value?.key === key && (tree.value || childMenuDocked.value || flyoutVisible.value);

function closeFlyout() {
  if (flyoutVisible.value) props.menu.resetToActiveModule();
}

/** 右方向键：打开菜单，收起状态下把焦点移进弹出的菜单 */
async function enterModule(key: string) {
  if (!isOpen(key)) props.menu.selectModule(key);
  await nextTick();
  flyout.value?.querySelector<HTMLElement>('a')?.focus();
}

function handleEscape() {
  if (!flyoutVisible.value) return;
  const trigger = root.value?.querySelector<HTMLElement>(`[data-menu-key="${shownModule.value?.key}"]`);
  closeFlyout();
  trigger?.focus();
}

// 菜单比屏幕长时，把当前页面那一项滚到看得见的位置
watch(
  activeItemKey,
  async () => {
    await nextTick();
    root.value?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: 'nearest' });
  },
  { immediate: true, flush: 'post' }
);

onClickOutside(root, closeFlyout);
onKeyStroke('Escape', handleEscape);
</script>

<template>
  <nav
    ref="root"
    class="sider"
    :class="{ 'is-icon-only': iconOnly, 'is-rail': rail }"
    :style="themeStore.siderVars"
    aria-label="ERP 主导航"
  >
    <div v-glass-spotlight class="sider-main" :style="rail ? { width: `${SIDER_RAIL_WIDTH}px` } : undefined">
      <div class="flex-center shrink-0" :style="{ height: `${themeStore.headerHeight}px` }">
        <BrandLogo :mark="!tree" />
      </div>

      <SimpleScrollbar class="min-h-0 flex-1">
        <ul class="flex-col gap-4px px-8px py-8px">
          <li v-for="item in modules" :key="item.key">
            <button
              v-if="item.children"
              type="button"
              class="sider-item"
              :class="{ 'is-active': activeModuleKey === item.key, 'is-open': isOpen(item.key) }"
              :data-menu-key="item.key"
              :title="iconOnly ? item.label : undefined"
              :aria-label="item.label"
              :aria-expanded="isOpen(item.key)"
              @click="menu.selectModule(item.key)"
              @keydown.right.prevent="enterModule(item.key)"
            >
              <ElIcon :size="18"><component :is="moduleIcon(item.key)" /></ElIcon>
              <span class="sider-item__label">{{ item.label }}</span>
              <TodoDot v-if="!(tree && isOpen(item.key))" class="sider-item__dot" :module="item" />
              <ElIcon class="sider-item__arrow" :size="12"><ArrowDown /></ElIcon>
            </button>
            <RouterLink
              v-else
              :to="item.to!"
              class="sider-item"
              :class="{ 'is-active': activeModuleKey === item.key }"
              :data-menu-key="item.key"
              :title="iconOnly ? item.label : undefined"
            >
              <ElIcon :size="18"><component :is="moduleIcon(item.key)" /></ElIcon>
              <span class="sider-item__label">{{ item.label }}</span>
            </RouterLink>
            <div v-if="tree && isOpen(item.key)" class="sider-children">
              <MenuLinks :sections="sections" :active-item-key="activeItemKey" />
            </div>
          </li>
        </ul>
      </SimpleScrollbar>

      <div v-if="showSettings" class="sider-footer">
        <RouterLink
          :to="{ name: 'system-settings' }"
          class="sider-item"
          :class="{ 'is-active is-current': activeItemKey === settingsMenu.key }"
          :data-menu-key="settingsMenu.key"
          :title="iconOnly ? settingsMenu.label : undefined"
        >
          <ElIcon :size="18"><component :is="moduleIcon(settingsMenu.key)" /></ElIcon>
          <span class="sider-item__label">{{ settingsMenu.label }}</span>
        </RouterLink>
      </div>
    </div>

    <div
      v-if="flyoutVisible || (rail && childMenuDocked)"
      ref="flyout"
      class="sider-panel"
      :class="{ 'is-flyout': flyoutVisible }"
      :style="{ width: `${PANEL_WIDTH}px` }"
    >
      <ChildPanel :menu="menu" />
    </div>
  </nav>
</template>

<style scoped lang="scss">
.sider {
  position: relative;
  display: flex;
  height: 100%;
  color: var(--erp-color-text-primary);
  box-shadow: 2px 0 8px rgb(29 35 41 / 6%);
}

.sider-main {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  background: var(--erp-color-surface);
}

.sider-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: transparent;
  font-size: 14px;
  text-align: left;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &__label {
    flex: 1;
  }

  &__arrow {
    color: var(--erp-color-text-muted);
    transition: transform 0.2s;
  }

  &.is-open &__arrow {
    transform: rotate(180deg);
  }

  &.is-active {
    color: var(--erp-color-selected-text);
    font-weight: 500;
  }

  &.is-current {
    background: var(--erp-color-selected);
  }
}

.is-icon-only .sider-item,
.is-rail .sider-item {
  justify-content: center;
  padding: 0;

  &.is-active {
    background: var(--erp-color-selected);
  }

  .sider-item__arrow {
    display: none;
  }

  // 图标在正中，红点挂在图标右上角
  .sider-item__dot {
    position: absolute;
    top: 8px;
    left: calc(50% + 8px);
  }
}

.is-icon-only .sider-item__label {
  display: none;
}

.is-rail .sider-item {
  flex-direction: column;
  gap: 2px;
  height: 56px;

  &.is-open:not(.is-active) {
    background: var(--erp-color-neutral-hover);
  }

  .sider-item__label {
    flex: none;
    font-size: 13px;
    line-height: 20px;
  }
}

.sider-children {
  --menu-link-indent: 40px;
  --menu-group-link-indent: 52px;
}

.sider-footer {
  flex: none;
  padding: 8px;
  border-top: 1px solid var(--erp-color-border-subtle);
}

.sider-panel {
  height: 100%;
  border-left: 1px solid var(--erp-color-border-subtle);

  &.is-flyout {
    position: absolute;
    top: 0;
    left: 100%;
    box-shadow: 6px 0 16px rgb(29 35 41 / 12%);
  }
}
</style>
