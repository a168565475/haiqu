import { reactive } from 'vue';
import { flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchMenuTodos } from '@/api/menuTodos';
import { apiClient } from '@/api/request';
import { useMenuTodoStore } from './index';

const auth = reactive({ user: { id: 1 } as object | null, identityGeneration: 0, identitySignature: 'a' });
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/menuTodos', () => ({ fetchMenuTodos: vi.fn() }));
const read = vi.mocked(fetchMenuTodos);

/** 不连服务器，只走一遍请求前后的处理 */
const send = (method: string) =>
  apiClient.request({
    method,
    url: '/x',
    adapter: async config => ({ data: {}, status: 200, statusText: '', headers: {}, config })
  });

describe('菜单角标的数字', () => {
  let store: ReturnType<typeof useMenuTodoStore>;
  beforeEach(async () => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    Object.assign(auth, { user: { id: 1 }, identityGeneration: 0 });
    read.mockResolvedValue({ counts: { 'purchase-inbounds': 2 }, plans: { METAL: 1 }, outsourcing: { SEWING: 3 } });
    setActivePinia(createPinia());
    store = useMenuTodoStore();
    store.start();
    await flushPromises();
  });
  afterEach(() => {
    store.stop();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('打开时读一次；一分钟内切换页面不重复读，过了才读', async () => {
    expect(store.counts).toEqual({ 'purchase-inbounds': 2 });
    expect(store.plans).toEqual({ METAL: 1 });
    expect(store.outsourcing).toEqual({ SEWING: 3 });
    expect(store.changes).toBe(0); // 头一次读到不算变
    expect(store.ready).toBe(true);
    store.refreshIfStale();
    expect(read).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(61_000);
    store.refreshIfStale();
    expect(read).toHaveBeenCalledTimes(2);
  });

  it('停在同一页，隔五分钟更新一次', () => {
    vi.advanceTimersByTime(300_000);
    expect(read).toHaveBeenCalledTimes(2);
  });

  it('电脑端由心跳计时，后台五分钟更新一次，有消息马上重读，停用后不再读取', async () => {
    store.stop();
    vi.stubGlobal('erpDesktop', { version: 2, onHeartbeat: vi.fn() });
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    try {
      read.mockClear();
      store.start();
      await flushPromises();
      vi.advanceTimersByTime(299_999);
      await store.heartbeat(false);
      expect(read).toHaveBeenCalledTimes(1);
      vi.advanceTimersByTime(1);
      await store.heartbeat(false);
      expect(read).toHaveBeenCalledTimes(2);
      await store.heartbeat(true);
      expect(read).toHaveBeenCalledTimes(3);
      store.stop();
      await store.heartbeat(true);
      expect(read).toHaveBeenCalledTimes(3);
    } finally {
      vi.restoreAllMocks();
    }
  });

  it('保存以后很快更新，连着保存只读一次；只是查询不触发', async () => {
    vi.advanceTimersByTime(20_000);
    await send('get');
    vi.advanceTimersByTime(5_000);
    expect(read).toHaveBeenCalledTimes(1);
    await send('post');
    await send('patch');
    vi.advanceTimersByTime(2_000);
    expect(read).toHaveBeenCalledTimes(2);
    await flushPromises();
    expect(store.changes).toBe(1); // 刚办完事：数字没变，别处的待办也要重新算
    await send('post');
    vi.advanceTimersByTime(5_000);
    expect(read).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(10_000);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it('读不到时保留上一次的数字', async () => {
    read.mockRejectedValueOnce(new Error('网络不可用'));
    vi.advanceTimersByTime(300_000);
    await flushPromises();
    expect(store.counts).toEqual({ 'purchase-inbounds': 2 });
  });

  it('换了账号马上清掉前一个账号的数字，晚到的旧结果不采用', async () => {
    let finishOld!: (value: Awaited<ReturnType<typeof fetchMenuTodos>>) => void;
    read.mockReturnValueOnce(
      new Promise(resolve => {
        finishOld = resolve;
      })
    );
    vi.advanceTimersByTime(300_000);
    read.mockResolvedValue({ counts: { 'purchase-orders': 5 }, plans: {}, outsourcing: {} });
    auth.identityGeneration = 1;
    expect(store.counts).toEqual({});
    expect(store.ready).toBe(false);
    await flushPromises();
    finishOld({ counts: { 'purchase-inbounds': 9 }, plans: {}, outsourcing: {} });
    await flushPromises();
    expect(store.counts).toEqual({ 'purchase-orders': 5 });
    auth.user = null;
    expect(store.counts).toEqual({});
  });
});
