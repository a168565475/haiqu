<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue';
import type { VNode } from 'vue';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { AdminLayout } from '@sa/materials';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useThemeStore } from '@/store/modules/theme';
import { vGlassSpotlight } from '@/directives/glassSpotlight';
import AccountSwitchTransitionView from '@/views/auth/AccountSwitchTransitionView.vue';
import GlobalContent from '../modules/global-content/index.vue';
import GlobalHeader from '../modules/global-header/index.vue';
import ChildPanel from '../modules/global-menu/child-panel.vue';
import GlobalMenu from '../modules/global-menu/index.vue';
import GlobalTab from '../modules/global-tab/index.vue';
import { useErpMenu } from '../use-erp-menu';

const props = defineProps<{
  route: RouteLocationNormalizedLoaded;
  page?: VNode;
  /** 当前页面是否由当前身份打开；身份切换途中不渲染业务内容 */
  identityCurrent: boolean;
  switchBusy: boolean;
  switchError: string;
}>();
const emit = defineEmits<{ switchAccount: []; returnAdmin: []; verifyIdentity: [] }>();

const themeStore = useThemeStore();
const menu = useErpMenu();
const { layoutMode, siderVisible, siderWidth } = menu;

const menuTodos = useMenuTodoStore();
menuTodos.start();
watch(() => props.route.path, menuTodos.refreshIfStale);
onBeforeUnmount(menuTodos.stop);
</script>

<template>
  <AdminLayout
    scroll-el-id="erp-main-content"
    common-class=""
    :mode="layoutMode.startsWith('vertical') ? 'vertical' : 'horizontal'"
    :header-height="themeStore.headerHeight"
    :tab-visible="themeStore.tabVisible"
    :tab-height="themeStore.tabHeight"
    :footer-visible="false"
    :sider-visible="siderVisible"
    :sider-width="siderWidth"
    content-class="min-h-0"
  >
    <template #header>
      <GlobalHeader
        :menu="menu"
        :switch-busy="switchBusy"
        :switch-error="switchError"
        @switch-account="emit('switchAccount')"
        @return-admin="emit('returnAdmin')"
        @verify-identity="emit('verifyIdentity')"
      />
    </template>
    <template #tab><GlobalTab /></template>
    <template #sider>
      <GlobalMenu v-if="layoutMode.startsWith('vertical')" :menu="menu" />
      <ChildPanel v-else v-glass-spotlight :menu="menu" :style="themeStore.siderVars" />
    </template>
    <GlobalContent v-if="identityCurrent" :route="route" :page="page" />
    <AccountSwitchTransitionView v-else />
  </AdminLayout>
</template>
