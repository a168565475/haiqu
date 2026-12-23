import { computed, onBeforeUnmount, ref } from 'vue';
import * as api from '@/api/wecom';
import type { WeComBinding } from '@/types/wecom';

export function useMessageRecipients() {
  const recipients = ref<WeComBinding[]>([]);
  const recipientId = ref('');
  const recipientLoading = ref(false);
  const recipientError = ref('');
  const selectedRecipient = computed(() => recipients.value.find(item => item.id === recipientId.value));
  let disposed = false;

  /** 绑定名单分页返回，读完所有页才能判断是不是只有一个人 */
  async function fetchBindings(page: number): Promise<WeComBinding[]> {
    const result = await api.getWeComBindings({ search: '', status: '', page });
    const finished = !result.data.length || result.page * result.page_size >= result.count;
    if (disposed || finished) return result.data;
    return [...result.data, ...(await fetchBindings(result.page + 1))];
  }

  async function loadRecipients() {
    if (recipientLoading.value) return;
    recipientLoading.value = true;
    recipientError.value = '';
    try {
      const bindings = await fetchBindings(1);
      if (disposed) return;
      recipients.value = bindings.filter(item => item.role_status !== 'inactive');
      if (!selectedRecipient.value) {
        recipientId.value = recipients.value.length === 1 ? recipients.value[0].id : '';
      }
    } catch (error) {
      if (disposed) return;
      recipientError.value = `无法读取已绑定员工。${api.wecomError(error)}`;
      recipients.value = [];
      recipientId.value = '';
    } finally {
      recipientLoading.value = false;
    }
  }

  onBeforeUnmount(() => {
    disposed = true;
    recipients.value = [];
  });

  return { recipients, recipientId, recipientLoading, recipientError, selectedRecipient, loadRecipients };
}
