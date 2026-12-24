import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue';
import { useRoute } from 'vue-router';
import { createPageTab } from '@/utils/pageTabs';

interface UnsavedForm {
  tabId: () => string | undefined;
  changed: () => boolean;
  /** 内容已自动存在本机，关掉也能找回，不用提醒 */
  autoSaved?: boolean;
}

/** 当前打开着的填写页；只在要关页签、挤掉页签时才比对内容，平时不占性能 */
const forms = new Set<UnsavedForm>();

export const hasUnsavedChanges = (tabId: string) =>
  [...forms].some(form => !form.autoSaved && form.tabId() === tabId && form.changed());

export const hasAnyUnsavedChanges = () => [...forms].some(form => !form.autoSaved && form.changed());

/** 填到一半的页签，不管有没有自动保存都不能被挤掉 */
export const isHalfFilled = (tabId: string) => [...forms].some(form => form.tabId() === tabId && form.changed());

function register(form: UnsavedForm) {
  onMounted(() => forms.add(form));
  onBeforeUnmount(() => forms.delete(form));
}

/** 会自动存草稿的填写页登记：有草稿时页签一直留着 */
export function useAutoSavedDraft(hasDraft: () => boolean) {
  const route = useRoute();
  register({ tabId: () => createPageTab(route)?.id, changed: hasDraft, autoSaved: true });
}

/**
 * 填写页登记自己的内容，填到一半时页签不会被挤掉，关闭前会先问。
 * 页面第一次读完资料（ready）后的内容算“没改过”；保存成功后调用 markSaved。
 */
export function useUnsavedChanges(content: () => unknown, ready: () => boolean = () => true) {
  const route = useRoute();
  let baseline: string | null = null;
  const read = () => JSON.stringify(content()) ?? '';

  function markSaved() {
    baseline = read();
  }

  watch(
    ready,
    async value => {
      if (!value || baseline !== null) return;
      // 等默认值、唯一选项自动带出后再记
      await nextTick();
      if (ready() && baseline === null) markSaved();
    },
    { immediate: true, flush: 'post' }
  );

  register({
    tabId: () => createPageTab(route)?.id,
    changed: () => baseline !== null && read() !== baseline
  });

  return { markSaved };
}
