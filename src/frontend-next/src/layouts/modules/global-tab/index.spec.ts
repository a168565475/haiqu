import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it } from 'vitest';
import { usePageTabsStore } from '@/stores/pageTabs';
import GlobalTab from './index.vue';

const page = { template: '<i />' };
const erp = (label: string) => ({ layout: 'erp' as const, breadcrumbs: [{ label }] });

async function setup() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: page, meta: erp('工作台') },
      ...['a', 'b', 'c'].map(name => ({ path: `/${name}`, name, component: page, meta: erp(name) }))
    ]
  });
  const store = usePageTabsStore();
  store.accountId = '1';
  router.afterEach(to => store.recordRoute(to));
  for (const path of ['/', '/a', '/b', '/c']) await router.push(path);
  const wrapper = mount(GlobalTab, { global: { plugins: [router] } });
  const close = async (name: string) => {
    await wrapper.get(`[aria-label="关闭${name}"]`).trigger('click');
    await flushPromises();
  };
  return { router, store, close };
}

describe('关闭页签后停在哪一页', () => {
  beforeEach(() => {
    sessionStorage.clear();
    setActivePinia(createPinia());
  });

  it('先回左边的页面；左边只剩工作台时去右边，全关掉才回工作台', async () => {
    const { router, store, close } = await setup();
    await close('c');
    expect(router.currentRoute.value.path).toBe('/b');
    await router.push('/a');
    await close('a');
    expect(router.currentRoute.value.path).toBe('/b');
    await close('b');
    expect(router.currentRoute.value.path).toBe('/');
    expect(store.tabs).toHaveLength(1);
  });
});
