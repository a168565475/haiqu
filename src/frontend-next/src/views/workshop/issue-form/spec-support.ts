import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { vi } from 'vitest';
import { apiClient } from '@/api/request';
import MaterialIssuePartitions from '@/components/workshop/MaterialIssuePartitions.vue';
import type { MaterialRequirement } from '@/types/materialIssue';
import { product, semi } from './spec-fixtures';
import { api, route } from './spec-mocks';
import type { useIssueForm } from './use-issue-form';
import IssueForm from './index.vue';

const wrappers: VueWrapper[] = [];
export const track = <Wrapper extends VueWrapper>(wrapper: Wrapper) => {
  wrappers.push(wrapper);
  return wrapper;
};

export const dialogStub = {
  props: { modelValue: Boolean, title: String },
  template: '<section><slot/><slot name="footer"/></section>'
};
const partitionsStub = { template: '<div />', methods: { openInitialRawPicker() {} } };

export async function formView(renderPartitions = false, realDialog = false) {
  const wrapper = track(
    mount(IssueForm, {
      global: {
        plugins: [ElementPlus, createPinia()],
        stubs: {
          MaterialIssuePartitions: renderPartitions ? false : partitionsStub,
          AppWindowDialog: realDialog ? false : dialogStub
        }
      }
    })
  );
  await flushPromises();
  return wrapper;
}

/** 选料窗口；页面里还有产品图片等其他窗口，不能直接取第一个 */
export const pickerDialog = (view: VueWrapper) => view.getComponent(MaterialIssuePartitions).getComponent(dialogStub);

/** 表单内部状态，用来直接填数量和检查提交内容 */
export const formState = (view: VueWrapper) =>
  (view.vm as unknown as { issueForm: ReturnType<typeof useIssueForm> }).issueForm;

export async function clickText(view: VueWrapper, text: string) {
  await view
    .findAll('button')
    .find(button => button.text() === text)!
    .trigger('click');
  await flushPromises();
}

export function resetForm() {
  vi.resetAllMocks();
  setActivePinia(createPinia());
  vi.spyOn(apiClient, 'get').mockResolvedValue({
    data: new File(['png'], 'server-image.png', { type: 'image/png' }),
    headers: {}
  });
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = vi.fn(() => 'blob:server-image.png');
      static revokeObjectURL = vi.fn();
    }
  );
  route.name = '';
  route.params = {};
  route.query = {
    production_task_id: 'task-1',
    product_line_id: 'product-1',
    schedule_product_id: 'schedule-product-1',
    plan_category: 'ASSEMBLY'
  };
  api.options.mockResolvedValue({
    production_tasks: [{ id: 'task-1', task_number: '生产001', customer_name: '客户' }],
    workshops: [{ id: 'workshop-1', name: '装配车间' }],
    recipients: [{ id: 'recipient-1', name: '领料人', workshop_id: 'workshop-1' }]
  });
  api.products.mockResolvedValue([product]);
  api.requirements.mockResolvedValue({ items: [structuredClone(semi)] as MaterialRequirement[], blockers: [] });
}

export function cleanupForm() {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
}
