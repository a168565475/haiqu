<script setup lang="ts">
import { ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ArrowDown } from '@element-plus/icons-vue';
import { groupSections } from '../../use-erp-menu';
import type { ErpMenu } from '../../use-erp-menu';
import MenuLinks from './menu-links.vue';
import TodoDot from './todo-dot.vue';

/** 顶部的一级菜单。顶部布局点开是下拉菜单；混合布局点了换左侧的子菜单 */
const props = defineProps<{ menu: ErpMenu }>();
const {
  modules,
  settingsMenu,
  showSettings,
  activeItemKey,
  activeModuleKey,
  shownModule,
  layoutMode,
  childMenuDocked
} = props.menu;

const openKey = ref('');
const route = useRoute();
watch(
  () => route.path,
  () => {
    openKey.value = '';
  }
);

function setOpen(key: string, visible: boolean) {
  if (visible) openKey.value = key;
  else if (openKey.value === key) openKey.value = '';
}
</script>

<template>
  <nav class="top-menu" aria-label="ERP 主导航">
    <template v-for="item in modules" :key="item.key">
      <RouterLink
        v-if="!item.children"
        :to="item.to!"
        class="top-item"
        :class="{ 'is-active': activeModuleKey === item.key }"
      >
        {{ item.label }}
      </RouterLink>
      <ElPopover
        v-else-if="layoutMode === 'horizontal'"
        :visible="openKey === item.key"
        trigger="click"
        placement="bottom-start"
        :width="200"
        :show-arrow="false"
        :persistent="false"
        @update:visible="setOpen(item.key, $event)"
      >
        <template #reference>
          <!-- 包一层：浮层会改写触发元素上的 aria 属性 -->
          <span class="flex-none">
            <button
              type="button"
              class="top-item"
              :class="{ 'is-active': activeModuleKey === item.key }"
              :data-menu-key="item.key"
              :aria-expanded="openKey === item.key"
            >
              {{ item.label }}
              <TodoDot :module="item" />
              <ElIcon :size="12"><ArrowDown /></ElIcon>
            </button>
          </span>
        </template>
        <div class="max-h-70vh overflow-auto -m-6px">
          <MenuLinks :sections="groupSections(item.children)" :active-item-key="activeItemKey" @select="openKey = ''" />
        </div>
      </ElPopover>
      <button
        v-else
        type="button"
        class="top-item"
        :class="{ 'is-active': childMenuDocked ? shownModule?.key === item.key : activeModuleKey === item.key }"
        :data-menu-key="item.key"
        @click="menu.selectModule(item.key)"
      >
        {{ item.label }}
        <TodoDot :module="item" />
      </button>
    </template>
    <RouterLink
      v-if="showSettings"
      :to="{ name: 'system-settings' }"
      class="top-item"
      :class="{ 'is-active': activeItemKey === settingsMenu.key }"
    >
      {{ settingsMenu.label }}
    </RouterLink>
  </nav>
</template>

<style scoped lang="scss">
.top-menu {
  display: flex;
  min-width: 0;
  flex: 1;
  gap: 2px;
  overflow: auto hidden;
  scrollbar-width: none;
}

.top-item {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  height: 36px;
  padding: 0 12px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: transparent;
  font-size: 14px;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &.is-active {
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 500;
  }
}
</style>
