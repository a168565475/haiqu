import type { Component } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import RowActions from '@/components/list/row-actions.vue';
import type { RowAction } from '@/components/list/row-action';

/** 挂载真实列表页；names 是页面会跳转到的路由名 */
export async function mountListPage(page: Component, url: string, names: string[]) {
  const blank = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/list', component: blank },
      ...names.map(name => ({ path: `/${name}/:customerId?/:taskId?`, name, component: blank }))
    ]
  });
  await router.push(url);
  const wrapper = mount(page, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
  return { wrapper, router };
}

export function button(wrapper: VueWrapper, text: string) {
  const found = wrapper.findAll('button').find(item => item.text().startsWith(text));
  if (!found) throw new Error(`没有找到按钮：${text}`);
  return found;
}

/** 第一行「选择」菜单里的操作 */
export function rowActionKeys(wrapper: VueWrapper) {
  const props = wrapper.findComponent(RowActions as Component).props() as { actions: RowAction[] };
  return props.actions.map(action => action.key);
}
