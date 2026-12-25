import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import type { Component } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { canOpenSystemSetting } from '@/config/systemSettings';
import type { SystemSettingsEntry, SystemSettingsKey } from '@/config/systemSettings';
import { useAuthStore } from '@/stores/auth';

const loaders: Record<SystemSettingsKey, () => Promise<{ default: Component }>> = {
  production: () => import('../production-data/index.vue'),
  email: () => import('../email-accounts/index.vue'),
  inquiry: () => import('../inquiry-handling/index.vue'),
  masterData: () => import('../master-data/index.vue'),
  numberRules: () => import('../number-rules/index.vue'),
  notifications: () => import('../notifications/index.vue'),
  sendRecords: () => import('../notifications/modules/send-records.vue'),
  theme: () => import('../theme/index.vue'),
  parameters: () => import('../reference-data/index.vue'),
  wecom: () => import('../wecom/index.vue'),
  codex: () => import('../codex/index.vue'),
  access: () => import('../access/index.vue'),
  dictionary: () => import('../reference-data/index.vue'),
  aiModels: () => import('../ai-models/index.vue'),
  assistant: () => import('../assistant/index.vue')
};

interface SettingPage {
  canClose?: () => boolean | Promise<boolean>;
}

/** 配置窗口：打开前重新确认登录和权限，关闭前询问里面的页面，权限撤销时立即清空内容 */
export function useSettingWindow() {
  const auth = useAuthStore();
  const router = useRouter();
  const activeEntry = ref<SystemSettingsEntry>();
  const visible = ref(false);
  const checking = ref(false);
  const loading = ref(false);
  const loadError = ref(false);
  const currentView = shallowRef<Component>();
  const page = ref<SettingPage>();
  const bindPage = (instance: unknown) => {
    page.value = instance as SettingPage | undefined;
  };
  const activeAllowed = computed(
    () => activeEntry.value !== undefined && canOpenSystemSetting(auth, activeEntry.value.key)
  );
  /** 字典配置和业务参数共用一个页面，靠这个参数区分 */
  const pageProps = computed(() => {
    const key = activeEntry.value?.key;
    return key === 'parameters' || key === 'dictionary' ? { section: key } : {};
  });
  let requestVersion = 0;
  let disposed = false;

  async function loadSelectedPage() {
    const entry = activeEntry.value;
    if (!entry || !activeAllowed.value) return;
    requestVersion += 1;
    const version = requestVersion;
    loading.value = true;
    loadError.value = false;
    try {
      const module = await loaders[entry.key]();
      if (version === requestVersion && visible.value && activeAllowed.value) currentView.value = module.default;
    } catch (error) {
      if (version === requestVersion) {
        // eslint-disable-next-line no-console
        console.error('配置页面加载失败', error);
        loadError.value = true;
      }
    } finally {
      if (version === requestVersion) loading.value = false;
    }
  }

  /** 登录失效、待授权和无权限时不打开，并告诉用户原因 */
  async function confirmIdentity(entry: SystemSettingsEntry) {
    await auth.ensureAuthentication();
    if (disposed) return false;
    if (!auth.isAuthenticated) {
      await router.replace({ name: 'login', query: { redirect: '/settings' } });
      return false;
    }
    if (auth.waitingForRole) {
      await router.replace({ name: 'waiting-role' });
      return false;
    }
    if (!canOpenSystemSetting(auth, entry.key)) {
      ElMessage.warning('当前账号没有该配置的访问权限。');
      return false;
    }
    return true;
  }

  async function openSetting(entry: SystemSettingsEntry) {
    if (checking.value) return;
    if (visible.value) {
      ElMessage.info('请先还原或关闭当前配置窗口。');
      return;
    }
    checking.value = true;
    try {
      if (!(await confirmIdentity(entry))) return;
      activeEntry.value = entry;
      currentView.value = undefined;
      visible.value = true;
      await loadSelectedPage();
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error('配置入口身份检查失败', error);
      if (!disposed) ElMessage.error('无法确认登录状态，请稍后重试。');
    } finally {
      checking.value = false;
    }
  }

  async function beforeClose(done: () => void) {
    if (!activeAllowed.value || (await page.value?.canClose?.()) !== false) done();
  }

  function closed() {
    requestVersion += 1;
    currentView.value = undefined;
    activeEntry.value = undefined;
    loadError.value = false;
    loading.value = false;
  }

  watch(activeAllowed, allowed => {
    if (!visible.value) return;
    if (!allowed) {
      requestVersion += 1;
      currentView.value = undefined;
      loading.value = false;
    } else if (!currentView.value && !loading.value && !loadError.value) {
      loadSelectedPage();
    }
  });
  onBeforeUnmount(() => {
    disposed = true;
    requestVersion += 1;
  });

  return {
    activeEntry,
    visible,
    checking,
    loading,
    loadError,
    currentView,
    bindPage,
    pageProps,
    activeAllowed,
    loadSelectedPage,
    openSetting,
    beforeClose,
    closed
  };
}
