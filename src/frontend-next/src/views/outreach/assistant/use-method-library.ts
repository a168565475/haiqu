import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  fetchAssistantMethod,
  fetchAssistantMethods,
  fetchAssistantWebsites,
  outreachErrorMessage
} from '@/api/outreach';
import type { AssistantMethod, AssistantMethodDetail } from '@/types/outreach';
import type { AssistantTab } from './use-assistant';

/** 方法库和外贸网址：切到对应页签才读取，读过就不再读 */
export function useMethodLibrary(tab: Ref<AssistantTab>) {
  const methodGroup = ref('');
  const methodQuery = ref('');
  const methods = ref<AssistantMethod[]>([]);
  const websites = ref<Array<{ title: string; content: string }>>([]);
  const libraryLoading = ref(false);
  const libraryError = ref('');

  const methodDetail = ref<AssistantMethodDetail | null>(null);
  const methodOpen = ref(false);
  const methodLoading = ref(false);
  let latest = '';

  const filteredMethods = computed(() => {
    const query = methodQuery.value.trim().toLowerCase();
    return methods.value.filter(
      row =>
        (!methodGroup.value || row.group === methodGroup.value) &&
        (row.title.toLowerCase().includes(query) || row.id.toLowerCase().includes(query))
    );
  });

  async function loadLibrary() {
    libraryError.value = '';
    libraryLoading.value = true;
    try {
      if (tab.value === 'methods' && !methods.value.length) methods.value = await fetchAssistantMethods();
      if (tab.value === 'websites' && !websites.value.length) websites.value = await fetchAssistantWebsites();
    } catch (error) {
      libraryError.value = outreachErrorMessage(error);
    } finally {
      libraryLoading.value = false;
    }
  }

  async function openMethod(id: string) {
    latest = id;
    methodDetail.value = null;
    methodOpen.value = true;
    methodLoading.value = true;
    try {
      const detail = await fetchAssistantMethod(id);
      if (latest === id) methodDetail.value = detail;
    } catch (error) {
      if (latest !== id) return;
      ElMessage.error(outreachErrorMessage(error));
      methodOpen.value = false;
    } finally {
      if (latest === id) methodLoading.value = false;
    }
  }

  watch(tab, loadLibrary);

  return {
    methodGroup,
    methodQuery,
    methods,
    websites,
    libraryLoading,
    libraryError,
    methodDetail,
    methodOpen,
    methodLoading,
    filteredMethods,
    loadLibrary,
    openMethod
  };
}
