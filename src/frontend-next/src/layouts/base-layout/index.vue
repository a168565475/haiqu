<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue';
import type { VNode } from 'vue';
import type { RouteLocationNormalizedLoaded } from 'vue-router';
import { AdminLayout } from '@sa/materials';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useThemeStore } from '@/store/modules/theme';
import { useAssistantStore } from '@/store/modules/assistant';
import { vGlassSpotlight } from '@/directives/glassSpotlight';
import AssistantWindow from '@/components/assistant/assistant-window.vue';
import DesktopBridge from '@/components/desktop/desktop-bridge.vue';
import { useAuthStore } from '@/stores/auth';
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

// 换了人（登录、切换身份）就清空对话，重新问一次能不能用
const auth = useAuthStore();
const assistant = useAssistantStore();
watch(
  () => [auth.user?.id, auth.identityGeneration, auth.identityReady] as const,
  ([userId, generation, ready]) => {
    if (!userId) assistant.syncIdentity('');
    else if (ready) assistant.syncIdentity(`${userId}:${generation}`);
  },
  { immediate: true }
);

const menuTodos = useMenuTodoStore();
menuTodos.start();
watch(() => props.route.path, menuTodos.refreshIfStale);
onBeforeUnmount(menuTodos.stop);
</script>

<template>
  <div class="h-full flex">
    <DesktopBridge :identity-current="identityCurrent" />
    <AdminLayout
      class="min-w-0 flex-1"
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
    <AssistantWindow v-if="identityCurrent && assistant.visible" />
  </div>
</template>
