<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { ArrowDown, Brush, Check, Expand, Fold, Moon, Sunny, SwitchButton } from '@element-plus/icons-vue';
import { getLogoutErrorMessage } from '@/api/auth';
import { themeOptions, useThemeStore } from '@/store/modules/theme';
import { useAssistantStore } from '@/store/modules/assistant';
import { isWeComBrowser } from '@/utils/wecom';
import AssistantButton from '@/components/assistant/assistant-button.vue';
import AccountSwitchMenuItems from '@/components/auth/AccountSwitchMenuItems.vue';
import HeaderMessages from '@/components/navigation/HeaderMessages.vue';
import { useAuthStore } from '@/stores/auth';
import type { ErpMenu } from '../../use-erp-menu';
import BrandLogo from '../global-menu/brand-logo.vue';
import TopMenu from '../global-menu/top-menu.vue';
import ThemeDrawer from '../theme-drawer/index.vue';
import HeaderBreadcrumb from './header-breadcrumb.vue';
import MyTodosLink from './my-todos-link.vue';
import RefreshButton from './refresh-button.vue';

const props = defineProps<{ menu: ErpMenu; switchBusy: boolean; switchError: string }>();
const emit = defineEmits<{ switchAccount: []; returnAdmin: []; verifyIdentity: [] }>();

const { collapsed, layoutMode } = props.menu;
const topMenu = computed(() => layoutMode.value.startsWith('horizontal'));
const themeDrawerVisible = ref(false);
const router = useRouter();
const auth = useAuthStore();
const assistant = useAssistantStore();
const themeStore = useThemeStore();
const inWeCom = isWeComBrowser();
const loggingOut = ref(false);
const busy = computed(() => loggingOut.value || props.switchBusy);

const userName = computed(() => {
  const { user } = auth;
  return user?.employee?.display_name || user?.display_name || user?.username || '用户';
});
const canVerify = computed(
  () =>
    auth.identityRevalidationRequired ||
    Boolean(props.switchError) ||
    Boolean(auth.accountSwitch?.can_return && !auth.canReturnAdmin)
);
/** 企业微信内没有可执行的账号操作时只显示姓名 */
const nameOnly = computed(
  () => inWeCom && !auth.canSwitchAccount && !auth.accountSwitch?.can_return && !canVerify.value
);

async function logout() {
  loggingOut.value = true;
  try {
    await auth.logout();
    await router.replace({ name: 'login' });
    ElMessage.success('已安全退出');
  } catch (error) {
    ElMessage.error(getLogoutErrorMessage(error));
  } finally {
    loggingOut.value = false;
  }
}

function handleCommand(command: string) {
  if (busy.value) return;
  if (command === 'switch-account' && auth.canSwitchAccount) emit('switchAccount');
  else if (command === 'return-admin' && auth.canReturnAdmin) emit('returnAdmin');
  else if (command === 'verify-identity' && canVerify.value) emit('verifyIdentity');
  else if (command === 'logout' && !inWeCom) logout();
}
</script>

<template>
  <div class="global-header">
    <BrandLogo v-if="topMenu" class="mr-8px" />
    <button
      v-if="layoutMode !== 'horizontal'"
      type="button"
      class="header-button mr-8px"
      :aria-label="collapsed ? '展开菜单' : '收起菜单'"
      :title="collapsed ? '展开菜单' : '收起菜单'"
      @click="menu.toggleCollapse()"
    >
      <ElIcon :size="20"><component :is="collapsed ? Expand : Fold" /></ElIcon>
    </button>
    <TopMenu v-if="topMenu" :menu="menu" />
    <template v-else>
      <HeaderBreadcrumb v-if="themeStore.breadcrumbVisible" :menu="menu" />
      <div class="flex-1"></div>
    </template>
    <RefreshButton />
    <MyTodosLink />
    <AssistantButton />
    <!-- 用得了智能体的，消息在智能体里看 -->
    <HeaderMessages v-if="assistant.checked && !assistant.hasMessages" />
    <ElDropdown trigger="click" placement="bottom-end" @command="themeStore.setThemeScheme">
      <button type="button" class="header-button" aria-label="选择界面主题" title="选择界面主题">
        <ElIcon :size="18"><component :is="themeStore.darkMode ? Moon : Sunny" /></ElIcon>
      </button>
      <template #dropdown>
        <ElDropdownMenu>
          <ElDropdownItem
            v-for="option in themeOptions"
            :key="option.value"
            :command="option.value"
            :aria-current="themeStore.themeScheme === option.value ? 'true' : undefined"
          >
            <span class="flex-1">{{ option.label }}</span>
            <ElIcon v-if="themeStore.themeScheme === option.value" class="ml-8px mr-0!"><Check /></ElIcon>
          </ElDropdownItem>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
    <button
      type="button"
      class="header-button"
      aria-label="主题配置"
      title="主题配置"
      @click="themeDrawerVisible = true"
    >
      <ElIcon :size="18"><Brush /></ElIcon>
    </button>
    <ThemeDrawer v-model="themeDrawerVisible" />
    <span v-if="nameOnly" class="px-8px">{{ userName }}</span>
    <ElDropdown v-else trigger="click" placement="bottom-end" :disabled="busy" @command="handleCommand">
      <button
        type="button"
        class="header-button gap-8px px-8px"
        aria-label="打开用户菜单"
        :aria-busy="busy"
        :disabled="busy"
      >
        <span class="header-avatar" aria-hidden="true">{{ userName.slice(0, 1) }}</span>
        <span>{{ userName }}</span>
        <ElIcon :size="12"><ArrowDown /></ElIcon>
      </button>
      <template #dropdown>
        <ElDropdownMenu>
          <AccountSwitchMenuItems :busy="busy" :error="switchError" />
          <ElDropdownItem v-if="!inWeCom" command="logout" :disabled="busy">
            <ElIcon><SwitchButton /></ElIcon>
            <span>{{ loggingOut ? '正在退出…' : '退出登录' }}</span>
          </ElDropdownItem>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
  </div>
</template>

<style scoped lang="scss">
.global-header {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 4px;
  height: 100%;
  padding: 0 12px;
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 8%);
}

.header-button {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  min-width: 36px;
  height: 36px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: transparent;
  font-size: 14px;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }
}

.header-avatar {
  display: grid;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  color: var(--erp-color-text-inverse);
  background: var(--erp-color-brand);
  font-size: 13px;
  font-weight: 500;
  place-items: center;
}
</style>
