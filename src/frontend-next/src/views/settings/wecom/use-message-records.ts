import { computed, onBeforeUnmount, ref } from 'vue';
import * as api from '@/api/wecom';
import type { WeComMessageAttempt } from '@/types/wecom';

const PAGE_SIZE = 20;

export function useMessageRecords() {
  const attempts = ref<WeComMessageAttempt[]>([]);
  const recordCount = ref(0);
  const recordPage = ref(1);
  const recordLoading = ref(false);
  const recordError = ref('');
  const recordPages = computed(() => Math.max(1, Math.ceil(recordCount.value / PAGE_SIZE)));
  let request = 0;

  async function loadRecords(page = 1) {
    request += 1;
    const current = request;
    recordLoading.value = true;
    recordError.value = '';
    try {
      const result = await api.getWeComMessageAttempts({ page, page_size: PAGE_SIZE });
      if (current !== request) return;
      attempts.value = result.data;
      recordCount.value = result.count;
      recordPage.value = result.page;
    } catch (error) {
      if (current === request) recordError.value = `无法读取发送记录。${api.wecomError(error)}`;
    } finally {
      if (current === request) recordLoading.value = false;
    }
  }

  onBeforeUnmount(() => {
    request += 1;
    attempts.value = [];
  });

  return { attempts, recordCount, recordPage, recordPages, recordLoading, recordError, loadRecords };
}

export type MessageRecords = ReturnType<typeof useMessageRecords>;
