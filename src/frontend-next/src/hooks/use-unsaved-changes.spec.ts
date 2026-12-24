import { defineComponent, nextTick, reactive, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createPageTab } from '@/utils/pageTabs';
import {
  hasAnyUnsavedChanges,
  hasUnsavedChanges,
  isHalfFilled,
  useAutoSavedDraft,
  useUnsavedChanges
} from './use-unsaved-changes';

const route = { name: 'wage-scheme-new', path: '/a', fullPath: '/a', params: {}, query: {}, meta: { layout: 'erp' } };
vi.mock('vue-router', () => ({ useRoute: () => route }));
const tabId = () => createPageTab(route)!.id;

function mountForm(ready = ref(true)) {
  const form = reactive({ name: '' });
  let markSaved = () => {};
  const wrapper = mount(
    defineComponent({
      setup() {
        ({ markSaved } = useUnsavedChanges(
          () => form,
          () => ready.value
        ));
        return () => null;
      }
    })
  );
  return { wrapper, form, ready, markSaved: () => markSaved() };
}

describe('填写页未保存的内容', () => {
  let wrapper: ReturnType<typeof mount> | undefined;
  afterEach(() => wrapper?.unmount());

  it('读取资料时带出的内容不算修改，之后改了才算，改回原样又不算', async () => {
    const page = mountForm(ref(false));
    ({ wrapper } = page);
    page.form.name = '读回来的资料';
    await flushPromises();
    expect(hasUnsavedChanges(tabId())).toBe(false);
    page.ready.value = true;
    await flushPromises();
    expect(hasUnsavedChanges(tabId())).toBe(false);
    page.form.name = '改过';
    expect(hasUnsavedChanges(tabId())).toBe(true);
    expect(hasUnsavedChanges('别的页签')).toBe(false);
    page.form.name = '读回来的资料';
    expect(hasAnyUnsavedChanges()).toBe(false);
  });

  it('保存成功或页面关掉后不再提醒', async () => {
    const page = mountForm();
    ({ wrapper } = page);
    await flushPromises();
    page.form.name = '改过';
    page.markSaved();
    expect(hasAnyUnsavedChanges()).toBe(false);
    page.form.name = '再改';
    expect(hasAnyUnsavedChanges()).toBe(true);
    wrapper.unmount();
    wrapper = undefined;
    await nextTick();
    expect(hasAnyUnsavedChanges()).toBe(false);
  });

  it('会自动存草稿的页面：有草稿时页签不能挤掉，但关闭和刷新不用提醒', () => {
    const draft = ref(false);
    wrapper = mount(
      defineComponent({
        setup() {
          useAutoSavedDraft(() => draft.value);
          return () => null;
        }
      })
    );
    expect(isHalfFilled(tabId())).toBe(false);
    draft.value = true;
    expect(isHalfFilled(tabId())).toBe(true);
    expect(hasUnsavedChanges(tabId())).toBe(false);
    expect(hasAnyUnsavedChanges()).toBe(false);
  });
});
