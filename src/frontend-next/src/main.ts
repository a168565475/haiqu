import { createApp } from 'vue';
import './plugins/assets';
import { installIdentityRequestGuard } from '@/api/identityGuard';
import { apiClient } from '@/api/request';
import { useThemeStore } from '@/store/modules/theme';
import { hasAnyUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import { usePageTabsStore } from '@/stores/pageTabs';
import App from './App.vue';
import { router } from './router';
import { createRouteGuard } from './router/guard';
import { setupProgress } from './plugins/nprogress';
import { pinia } from './store';
import { keepUnsavedTabs } from './store/plugins/keep-unsaved-tabs';

const app = createApp(App);
app.use(pinia);
useThemeStore();
keepUnsavedTabs(usePageTabsStore());

// 刷新、关闭浏览器或转到旧前端的页面前，提醒还有没保存的内容
window.addEventListener('beforeunload', event => {
  if (hasAnyUnsavedChanges()) event.preventDefault();
});

// 必须早于首次导航安装，避免身份变化前发出的请求影响新身份
const auth = useAuthStore();
const removeIdentityGuard = installIdentityRequestGuard(
  apiClient,
  () => ({
    generation: auth.identityRequestGeneration,
    version: auth.identityVersion,
    blocked: !auth.identityReady
  }),
  () => auth.requireIdentityRevalidation()
);
app.onUnmount(removeIdentityGuard);
if (import.meta.hot) import.meta.hot.dispose(removeIdentityGuard);

setupProgress(router);
createRouteGuard(router);
app.use(router).mount('#app');
