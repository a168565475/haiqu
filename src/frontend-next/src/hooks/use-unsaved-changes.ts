import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue';
import { useRoute } from 'vue-router';
import { createPageTab } from '@/utils/pageTabs';

interface UnsavedForm {
  tabId: () => string | undefined;
  changed: () => boolean;
}

/** 当前打开着的填写页；只在要关页签、挤掉页签时才比对内容，平时不占性能 */
const forms = new Set<UnsavedForm>();

export const hasUnsavedChanges = (tabId: string) => [...forms].some(form => form.tabId() === tabId && form.changed());

export const hasAnyUnsavedChanges = () => [...forms].some(form => form.changed());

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

  const form: UnsavedForm = {
    tabId: () => createPageTab(route)?.id,
    changed: () => baseline !== null && read() !== baseline
  };
  onMounted(() => forms.add(form));
  onBeforeUnmount(() => forms.delete(form));

  return { markSaved };
}
