import type { Component } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { RouteRecordRaw } from 'vue-router';
import ElementPlus from 'element-plus';
import RowActions from '@/components/list/row-actions.vue';
import type { RowAction } from '@/components/list/row-action';

export const dialogStub = {
  props: { modelValue: Boolean, title: String },
  template:
    '<div v-if="modelValue" class="dialog-test"><h2 class="dialog-title">{{ title }}</h2><slot/><footer><slot name="footer"/></footer></div>'
};

interface MountOptions {
  /** 起始地址，默认就是本页 */
  url?: string;
  name?: string;
  /** 页面会链接到的其他路由名 */
  names?: string[];
  stubs?: Record<string, boolean | Component>;
  props?: Record<string, unknown>;
  /** 不等首批请求返回，用来测并发 */
  immediate?: boolean;
}

/** 用真实路由和 Element Plus 挂载财务页面；窗口换成普通容器，便于直接查找内容 */
export async function mountFinance(page: Component, options: MountOptions = {}) {
  const blank = { render: () => null };
  const name = options.name ?? 'finance-page';
  const routes: RouteRecordRaw[] = [
    { path: '/list', name, component: blank, meta: { queryState: true } },
    ...(options.names ?? []).map(item => ({
      path: `/${item}/:id?/:taskId?`,
      name: item,
      component: blank
    }))
  ];
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push(options.url ?? '/list');
  const wrapper = mount(page, {
    attachTo: document.body,
    props: options.props,
    global: { plugins: [router, ElementPlus], stubs: { AppWindowDialog: dialogStub, ...options.stubs } }
  });
  if (!options.immediate) await flushPromises();
  return { wrapper, router };
}

/** 文字完全相同的按钮 */
export const findButton = (wrapper: VueWrapper, text: string) =>
  wrapper.findAll('button').find(item => item.text() === text);

export function button(wrapper: VueWrapper, text: string) {
  const found = findButton(wrapper, text);
  if (!found) throw new Error(`没有找到按钮：${text}`);
  return found;
}

export async function click(wrapper: VueWrapper, text: string) {
  await button(wrapper, text).trigger('click');
  await flushPromises();
}

const rowActionsAt = (wrapper: VueWrapper, index: number) => wrapper.findAllComponents(RowActions as Component)[index];

export function rowActions(wrapper: VueWrapper, index = 0) {
  return (rowActionsAt(wrapper, index).props() as { actions: RowAction[] }).actions;
}

export async function runRowAction(wrapper: VueWrapper, key: string, index = 0) {
  rowActionsAt(wrapper, index).vm.$emit('select', key);
  await flushPromises();
}
