import type { RouteLocationNormalized, RouteLocationRaw, Router } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import {
  approveRouteIdentity,
  hasStaleRouteIdentity,
  isCleanIdentityLanding
} from '@/composables/useRouteIdentityBoundary';
import { useAuthStore } from '@/stores/auth';
import { applyReceiptTitle, movedPage, workbenchFor } from './entry-pages';
import { openLegacyPage } from './legacy';
import { resolveSafeRedirect } from './loginRedirect';
import { canOpenPage } from './pageAccess';
import { startWeComLoginIfNeeded, wecomRouteRedirect } from './wecomGuard';

type AuthStore = ReturnType<typeof useAuthStore>;
type NavigationGuardReturn = boolean | RouteLocationRaw;

/** 企业微信授权后由后端整页跳回，地址要带部署子路径 */
function deployedPath(fullPath: string) {
  return `${import.meta.env.BASE_URL}${fullPath.replace(/^\/+/, '')}`;
}

/** 登录后要去的知识库地址；知识库由后端提供，需要整页跳转 */
function knowledgeTarget(to: RouteLocationNormalized) {
  const target = to.name === 'login' ? resolveSafeRedirect(to.query.redirect) : '';
  return target.startsWith('/kb/') ? target : '';
}

interface GuardContext {
  to: RouteLocationNormalized;
  from: RouteLocationNormalized;
  auth: AuthStore;
  requiresAuth: boolean;
  /** 本次导航前已核验过的身份代次；首次打开时没有 */
  previousGeneration?: number;
}

/** 返回 undefined 表示放行到下一步 */
type GuardStep = (context: GuardContext) => NavigationGuardReturn | undefined;

/** 企业微信里直接打开的页面：服务暂时连不上时停在原地，不把人带去登录 */
const webviews = new Set(['warehouse-webview', 'role-workbench-webview']);

function serverUnreachable(error: unknown) {
  return isAxiosError(error) && (!error.response || error.response.status >= 500);
}

async function verifyIdentity({
  to,
  from,
  auth,
  requiresAuth
}: GuardContext): Promise<NavigationGuardReturn | undefined> {
  try {
    if (requiresAuth) await auth.ensureAuthentication();
    else await auth.initialize();
    return undefined;
  } catch (error) {
    if (auth.isAuthenticated && auth.waitingForRole) {
      return to.name === 'waiting-role' || to.name === 'wecom-error' ? true : { name: 'waiting-role' };
    }
    if (webviews.has(String(to.name)) && !from.matched.length && serverUnreachable(error)) return false;
    if (!requiresAuth) return true;
    if (auth.isAuthenticated) {
      ElMessage.error('暂时无法验证登录状态，请稍后重试。');
      if (from.matched.length) return false;
    }
    return { name: 'login', query: { redirect: to.fullPath } };
  }
}

/** 其他标签页切换过身份时，旧身份发起的跳转不能带着原单据地址继续 */
const rejectStaleIdentity: GuardStep = ({ to, from, auth, previousGeneration }) => {
  if (previousGeneration === undefined) return undefined;
  const staleSource = from.meta.requiresAuth && hasStaleRouteIdentity(from, auth) && !isCleanIdentityLanding(to);
  if (previousGeneration === auth.identityGeneration && !staleSource) return undefined;
  let name = 'home';
  if (!auth.isAuthenticated) name = 'login';
  else if (auth.waitingForRole) name = 'waiting-role';
  return { name, params: {}, query: {}, hash: '', replace: true };
};

/** 匿名会话仍持有管理员返回凭证时，不用企业微信自动登录覆盖 */
const keepAdminReturn: GuardStep = ({ auth, requiresAuth }) => {
  if (auth.isAuthenticated || !auth.accountSwitch?.can_return || !requiresAuth) return undefined;
  return { name: 'login', params: {}, query: {}, hash: '', replace: true };
};

const handleWeCom: GuardStep = ({ to, auth, requiresAuth }) => {
  const target = knowledgeTarget(to);
  const nextPath = target && !auth.accountSwitch?.can_return ? target : deployedPath(to.fullPath);
  if (startWeComLoginIfNeeded(to.name, requiresAuth, auth.isAuthenticated, nextPath)) return false;
  return wecomRouteRedirect(to.name, auth.isAuthenticated, auth.waitingForRole);
};

const handleLogin: GuardStep = ({ to, auth, requiresAuth }) => {
  if (requiresAuth && !auth.isAuthenticated) return { name: 'login', query: { redirect: to.fullPath } };
  if (to.name !== 'login' || !auth.isAuthenticated || !auth.authenticationVerified) return undefined;
  const target = knowledgeTarget(to);
  if (!target) return { name: 'home' };
  window.location.replace(target);
  return false;
};

const openMovedPage: GuardStep = ({ to, auth }) => movedPage(to, auth);

const checkPermission: GuardStep = ({ to, auth, requiresAuth }) => {
  if (!requiresAuth || canOpenPage(to.name, auth)) return undefined;
  ElMessage.warning('当前岗位没有此页面的访问权限。');
  return { name: 'home', query: {}, hash: '', replace: true };
};

/** 只带上消息卡片的收件编号，其他参数不透传 */
const openHome: GuardStep = ({ to, auth }) => {
  const name = to.name === 'home' && workbenchFor(auth);
  if (!name) return undefined;
  const { notification } = to.query;
  return { name, query: notification === undefined ? {} : { notification } };
};

/** 顺序与旧前端 router/index.ts 的守卫一致，调整前先核对那边的说明 */
const steps = [
  rejectStaleIdentity,
  keepAdminReturn,
  handleWeCom,
  handleLogin,
  openMovedPage,
  checkPermission,
  openHome
];

export function createRouteGuard(router: Router) {
  router.beforeEach(async (to, from) => {
    // 身份写操作要等待这次导航完成，不能在这里读取身份
    if (to.name === 'account-switch-transition') return true;

    if (to.meta.legacy) {
      openLegacyPage(to, from);
      return false;
    }
    applyReceiptTitle(to);

    const auth = useAuthStore();
    const context: GuardContext = {
      to,
      from,
      auth,
      requiresAuth: to.meta.requiresAuth === true,
      previousGeneration: auth.initialized ? auth.identityGeneration : undefined
    };
    const interrupted = await verifyIdentity(context);
    if (interrupted !== undefined) return interrupted;

    for (const step of steps) {
      const result = step(context);
      if (result !== undefined) return result;
    }
    approveRouteIdentity(to, auth);
    return true;
  });
}
