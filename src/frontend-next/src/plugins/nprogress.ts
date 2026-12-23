import type { Router } from 'vue-router';
import NProgress from 'nprogress';

export function setupProgress(router: Router) {
  NProgress.configure({ showSpinner: false, trickleSpeed: 120 });
  // 筛选、翻页只改地址参数，不算换页
  router.beforeEach((to, from) => {
    if (to.path !== from.path) NProgress.start();
  });
  router.afterEach(() => NProgress.done());
  router.onError(() => NProgress.done());
}
