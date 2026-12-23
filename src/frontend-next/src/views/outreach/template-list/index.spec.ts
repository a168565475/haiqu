import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createTemplateSet, fetchTemplateSets } from '@/api/outreach';
import { button, mountListPage } from '@/test/list-page';
import TemplateList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchTemplateSets: vi.fn(),
  createTemplateSet: vi.fn()
}));

let wrapper: VueWrapper;
beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('outreach.view_templateset');
  vi.mocked(fetchTemplateSets).mockResolvedValue({
    data: [{ id: 't1', version: 'v1', name: '五封开发信', day_offsets: [0, 3], languages: ['en'], status: 'DRAFT' }]
  } as never);
});
afterEach(() => wrapper.unmount());

it('新建后直接进编辑页；失败原因留在窗口里', async () => {
  wrapper = (await mountListPage(TemplateList, '/list', ['outreach-template-editor'])).wrapper;
  expect(wrapper.text()).not.toContain('新建版本');
  wrapper.unmount();

  permissions.add('outreach.add_templateset');
  const page = await mountListPage(TemplateList, '/list', ['outreach-template-editor']);
  wrapper = page.wrapper;
  await button(wrapper, '新建版本').trigger('click');
  await flushPromises();
  const view = document.querySelector<HTMLElement>('.app-window-dialog')!;
  const inputs = view.querySelectorAll('input');
  inputs[0].value = ' v2 ';
  inputs[0].dispatchEvent(new Event('input'));
  inputs[1].value = '新模板';
  inputs[1].dispatchEvent(new Event('input'));
  const submit = async () => {
    [...view.querySelectorAll('button')].find(item => item.textContent?.trim() === '创建并编辑')!.click();
    await flushPromises();
  };
  vi.mocked(createTemplateSet).mockRejectedValueOnce(new Error('版本号已存在'));
  await submit();
  expect(view.textContent).toContain('版本号已存在');
  vi.mocked(createTemplateSet).mockResolvedValueOnce({ data: { id: 't2' }, etag: null } as never);
  await submit();
  expect(createTemplateSet).toHaveBeenLastCalledWith({
    version: 'v2',
    name: '新模板',
    day_offsets: [0, 3, 8, 14, 22],
    notes: ''
  });
  expect(page.router.currentRoute.value.name).toBe('outreach-template-editor');
});
