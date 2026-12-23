import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { type LocationQuery, createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import { useAuthStore } from '@/stores/auth';
import WorkshopTrainingDataView from './index.vue';

const adapter = vi.fn();
const previous = apiClient.defaults.adapter;
const url = new URL(apiClient.getUri({ url: '/api/workshop-training/manage/' }), window.location.href).href;
const result = (responseURL: string, type = 'text/html; charset=utf-8') => ({
  data: '<html><h1>车间练习数据</h1></html>',
  status: 200,
  statusText: 'OK',
  headers: { 'content-type': type },
  request: { responseURL }
});
async function render(query: LocationQuery = {}) {
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/settings/workshop-training', component: WorkshopTrainingDataView }]
  });
  await router.push({ path: '/settings/workshop-training', query });
  auth.applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'qa',
      display_name: '管理测试',
      is_superuser: true,
      employee: null,
      permissions: [],
      data_scope: 'ALL'
    }
  });
  const page = mount(WorkshopTrainingDataView, { global: { plugins: [pinia, router], stubs: { ElButton: true } } });
  return { auth, page, router };
}
enableAutoUnmount(afterEach);
beforeEach(() => {
  adapter.mockReset();
  apiClient.defaults.adapter = adapter;
});
afterEach(() => {
  apiClient.defaults.adapter = previous;
});

describe('车间练习数据管理页面', () => {
  it('只展示原接口的 HTML，退出账号立即释放文档', async () => {
    adapter.mockResolvedValue(result(url));
    const { page, auth } = await render();
    await flushPromises();
    expect(page.get('iframe').attributes('srcdoc')).toContain('车间练习数据');
    auth.clearAuthentication();
    await flushPromises();
    expect(page.find('iframe').exists()).toBe(false);
  });
  it.each([
    ['https://other.invalid/page', 'text/html'],
    [url, 'application/json']
  ])('拒绝重定向或非 HTML：%s %s', async (destination, type) => {
    adapter.mockResolvedValue(result(destination, type));
    const { page } = await render();
    await flushPromises();
    expect(page.find('iframe').exists()).toBe(false);
    expect(page.get('[role="alert"]').text()).toContain('失败');
  });
  it.each(['METAL', 'SEWING', 'ASSEMBLY'])(
    '管理员选 %s 的手机或电脑时使用对应预览，无效参数退回管理页',
    async workshop => {
      const target = 'http://localhost:8064/__training__/start/?session=example';
      adapter.mockImplementation(async config =>
        config.params?.native === 1
          ? { ...result(target, 'application/json'), data: { url: target } }
          : result(new URL(apiClient.getUri(config), window.location.href).href)
      );
      const { page, router, auth } = await render({ workshop, device: 'mobile' });
      await flushPromises();
      expect(adapter.mock.lastCall?.[0]).toMatchObject({
        url: '/api/workshop-training/preview/',
        params: { workshop, device: 'mobile', native: 1 },
        timeout: 180000
      });
      expect(page.get('iframe.mobile-preview').attributes('title')).toBe('车间引导试用');
      expect(page.get('iframe').attributes('src')).toBe(target);
      expect(page.get('iframe').attributes('srcdoc')).toBeUndefined();
      await router.replace({ query: { workshop, device: 'desktop' } });
      await flushPromises();
      expect(adapter.mock.lastCall?.[0]).toMatchObject({
        url: '/api/workshop-training/preview/',
        params: { workshop, device: 'desktop', native: 1 }
      });
      expect(page.get('iframe').classes()).not.toContain('mobile-preview');
      await router.replace({ query: { workshop: 'WAREHOUSE', device: 'mobile' } });
      await flushPromises();
      expect(adapter.mock.lastCall?.[0].url).toBe('/api/workshop-training/manage/');
      expect(page.get('iframe').attributes('title')).toBe('车间练习数据');
      auth.user!.is_superuser = false;
      await router.replace({ query: { workshop, device: 'mobile' } });
      await flushPromises();
      expect(page.find('iframe').exists()).toBe(false);
    }
  );
});
