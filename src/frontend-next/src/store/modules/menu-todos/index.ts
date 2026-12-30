import { computed, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { fetchMenuTodos } from '@/api/menuTodos';
import { apiClient } from '@/api/request';
import { desktop } from '@/utils/desktop';
import { useAuthStore } from '@/stores/auth';
import type { MenuTodos } from '@/types/menuTodos';

/** 切换页面时，数字超过这么久才重新读 */
const STALE = 60_000;
/** 停在同一页时隔多久更新一次 */
const POLL = 300_000;
/** 保存之后稍等一下再读；连着保存时合并成一次，两次读取至少隔 GAP */
const AFTER_WRITE = 1_500;
const GAP = 15_000;

const readOnly = ['get', 'head', 'options'];

/** 菜单角标的数字。读不到时保留上一次的，不打扰正在做的事 */
export const useMenuTodoStore = defineStore('menu-todos', () => {
  const auth = useAuthStore();
  const counts = ref<MenuTodos['counts']>({});
  const plans = ref<MenuTodos['plans']>({});
  const outsourcing = ref<MenuTodos['outsourcing']>({});
  /** 读过一次了，不管读没读到 */
  const ready = ref(false);
  /** 真读到过数字 */
  const loaded = ref(false);
  /** 数字变过、或刚办完事几次；别处的待办据此重新算 */
  const changes = ref(0);
  const identity = computed(() =>
    auth.user && !auth.waitingForRole && !auth.identityTransitionPending && !auth.identityRevalidationRequired
      ? JSON.stringify([auth.identityGeneration, auth.identitySignature])
      : ''
  );

  let running = false;
  let loadedAt = 0;
  /** 上次读到的数字；换了账号就清掉 */
  let last = '';
  let request: AbortController | undefined;
  let afterWrite: ReturnType<typeof setTimeout> | undefined;
  let poll: ReturnType<typeof setInterval> | undefined;
  let interceptor: number | undefined;

  function cancel() {
    request?.abort();
    clearTimeout(afterWrite);
    afterWrite = undefined;
  }

  async function refresh(written = false) {
    if (!running || !identity.value) return;
    cancel();
    const current = new AbortController();
    request = current;
    loadedAt = Date.now();
    try {
      const result = await fetchMenuTodos(current.signal);
      if (current.signal.aborted) return;
      counts.value = result.counts;
      plans.value = result.plans;
      outsourcing.value = result.outsourcing ?? {};
      const now = JSON.stringify(result);
      if (last && (written || last !== now)) changes.value += 1;
      last = now;
      loaded.value = true;
    } catch {
      // 下次切换页面或到时间再读
    } finally {
      if (request === current) ready.value = true;
    }
  }

  function refreshIfStale() {
    if (document.visibilityState === 'visible' && Date.now() - loadedAt > STALE) refresh();
  }

  function heartbeat(arrived: boolean) {
    if (arrived || Date.now() - loadedAt >= POLL) return refresh(arrived);
    return undefined;
  }

  /** 收了货、下了单，数字跟着变 */
  function refreshAfterWrite() {
    afterWrite ??= setTimeout(() => refresh(true), Math.max(AFTER_WRITE, loadedAt + GAP - Date.now()));
  }

  function start() {
    if (running) return;
    running = true;
    interceptor = apiClient.interceptors.response.use(response => {
      if (!readOnly.includes((response.config.method ?? 'get').toLowerCase())) refreshAfterWrite();
      return response;
    });
    if (typeof desktop()?.onHeartbeat !== 'function') poll = setInterval(refreshIfStale, POLL);
    document.addEventListener('visibilitychange', refreshIfStale);
    refresh();
  }

  function stop() {
    running = false;
    cancel();
    clearInterval(poll);
    document.removeEventListener('visibilitychange', refreshIfStale);
    if (interceptor !== undefined) apiClient.interceptors.response.eject(interceptor);
  }

  // 换了账号，前一个账号的数字马上清掉
  watch(
    identity,
    () => {
      cancel();
      counts.value = {};
      plans.value = {};
      outsourcing.value = {};
      last = '';
      ready.value = false;
      loaded.value = false;
      refresh();
    },
    { flush: 'sync' }
  );

  return { identity, counts, plans, outsourcing, ready, loaded, changes, start, stop, refreshIfStale, heartbeat };
});
