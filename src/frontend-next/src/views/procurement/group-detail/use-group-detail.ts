import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import { usePurchaseAccess } from '../order-list/use-purchase-access';
import { useGroupCompletion } from './use-group-completion';
import { useGroupDeletion } from './use-group-deletion';

/** 包材采购详情 */
export function useGroupDetail() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();

  const { canView, canAdd, canDelete } = usePurchaseAccess(true);
  const canComplete = computed(
    () => auth.user?.is_superuser === true || auth.hasPermission('procurement.manage_packagingpurchase')
  );

  const returnToList = () => router.push({ name: 'packaging-purchases' });

  const group = ref<PurchaseGroup | null>(null);
  const groupEtag = ref('');
  const loading = ref(false);
  const errorMessage = ref('');
  // 读取、完成、删除共用一个序号：任何一项重新开始，之前没回来的结果都作废
  let version = 0;

  const context = {
    group,
    groupEtag,
    fetchGroup: (id: string) => fetchVersionedPurchaseGroup(id, undefined, true),
    startRequest() {
      version += 1;
      return version;
    },
    currentRequest: () => version,
    returnToList
  };
  const deleting = ref(false);
  const completion = useGroupCompletion(context, canComplete, deleting);
  const deletion = useGroupDeletion(context, {
    canDelete,
    deleting,
    completing: completion.completing,
    onStart() {
      completion.completionSuccess.value = '';
    }
  });

  async function load() {
    if (completion.completionSubmitting.value || completion.completionLoading.value || deleting.value) return;
    const request = context.startRequest();
    group.value = null;
    groupEtag.value = '';
    errorMessage.value = '';
    completion.clearCompletionMessages();
    deletion.deletionError.value = '';
    if (!canView.value) return;
    loading.value = true;
    try {
      const result = await context.fetchGroup(String(route.params.id));
      if (request !== version) return;
      group.value = result.data;
      groupEtag.value = result.etag;
    } catch (error) {
      if (request === version) {
        errorMessage.value = apiErrorMessage(error, { fallback: '包材采购加载失败，请重试。' });
      }
    } finally {
      if (request === version) loading.value = false;
    }
  }

  watch(
    () => route.params.id,
    () => {
      deletion.resetDeletion();
      completion.resetCompletion();
      load();
    },
    { immediate: true }
  );
  onBeforeUnmount(() => {
    version += 1;
  });

  return {
    canView,
    canAdd,
    canComplete,
    canDelete,
    group,
    groupEtag,
    loading,
    errorMessage,
    load,
    returnToList,
    deleting,
    ...completion,
    ...deletion
  };
}
