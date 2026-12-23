import type { Component } from 'vue';
import { mount } from '@vue/test-utils';
import { createPinia } from 'pinia';
import ElementPlus from 'element-plus';

/** 挂载真实的详情或表单页，只替换旧前端同步来的大窗口；路由由用例自己模拟 */
export function mountFormPage(page: Component, stubs: Record<string, boolean | Component> = {}) {
  return mount(page, {
    global: {
      plugins: [ElementPlus, createPinia()],
      stubs: {
        InquiryProductDialog: true,
        ProductionTaskImportPanel: true,
        ProductionTaskScheduleDialog: true,
        ...stubs
      }
    }
  });
}
