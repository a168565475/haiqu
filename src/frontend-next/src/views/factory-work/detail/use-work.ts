import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchFactoryWork, postFactoryFeedback } from '@/api/factoryWork';
import { onPageReturn } from '@/composables/usePageActive';
import { createClientUuid } from '@/utils/clientUuid';
import { taskRequestMessage } from '@/utils/taskFeedback';
import type { FactoryWork, FactoryWorkAction } from '@/types/factoryWork';

const messages: Record<FactoryWorkAction, string> = {
  accept: '已接单',
  progress: '进度已反馈',
  blocked: '已反馈阻碍',
  submit: '结果已提交，等待厂长验收'
};

/** 工作详情和反馈：按版本提交，失败保留已填写的内容 */
export function useWork() {
  const route = useRoute();
  const work = ref<FactoryWork>();
  const etag = ref('');
  const note = ref('');
  const loading = ref(false);
  const saving = ref<FactoryWorkAction>();
  const error = ref('');
  let request = 0;
  let retry: { signature: string; key: string } | undefined;

  const canReport = computed(() => work.value?.can_feedback && ['IN_PROGRESS', 'BLOCKED'].includes(work.value.status));
  const disabled = computed(() => loading.value || Boolean(saving.value) || !etag.value);

  function begin() {
    request += 1;
    return request;
  }

  function display(response: Awaited<ReturnType<typeof fetchFactoryWork>>) {
    work.value = response.data;
    etag.value = response.etag;
    error.value = !response.etag && response.data.can_feedback ? '未获取到工作版本，请刷新后操作。' : '';
  }

  async function load() {
    if (saving.value) return;
    const current = begin();
    loading.value = true;
    error.value = '';
    try {
      const response = await fetchFactoryWork(String(route.params.id));
      if (current === request) display(response);
    } catch (cause) {
      if (current !== request) return;
      work.value = undefined;
      error.value = taskRequestMessage(cause);
    } finally {
      if (current === request) loading.value = false;
    }
  }

  function messageFor(action: FactoryWorkAction) {
    if (!work.value?.can_feedback || disabled.value) return null;
    if (action === 'accept') return work.value.status === 'PENDING' ? '' : null;
    return (canReport.value && note.value.trim()) || null;
  }

  function showFailure(cause: unknown) {
    const status = (isAxiosError(cause) && cause.response?.status) || 0;
    if ([401, 403, 404].includes(status)) work.value = undefined;
    if ([409, 412, 428].includes(status)) etag.value = '';
    error.value = taskRequestMessage(cause);
  }

  async function feedback(action: FactoryWorkAction) {
    const message = messageFor(action);
    if (message === null || !work.value) return;
    const current = begin();
    const { id } = work.value;
    saving.value = action;
    error.value = '';
    try {
      // 网络中断后以原内容重试沿用同一键，不重复登记进度
      const signature = JSON.stringify([id, etag.value, action, message]);
      if (retry?.signature !== signature) retry = { signature, key: createClientUuid() };
      const response = await postFactoryFeedback(id, action, message, etag.value, retry.key);
      if (current !== request) return;
      display(response);
      retry = undefined;
      note.value = '';
      ElMessage.success(messages[action]);
    } catch (cause) {
      if (current === request) showFailure(cause);
    } finally {
      if (current === request) saving.value = undefined;
    }
  }

  watch(
    () => route.params.id,
    () => {
      note.value = '';
      etag.value = '';
      work.value = undefined;
      saving.value = undefined;
      retry = undefined;
      load();
    },
    { immediate: true }
  );
  onPageReturn(load);
  onBeforeUnmount(begin);

  return { work, note, loading, saving, error, canReport, disabled, load, feedback };
}
