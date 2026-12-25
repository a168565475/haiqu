import { computed, reactive, ref } from 'vue';
import type { ComputedRef } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseOrderOptions, PurchaseOrderSource } from '@/types/purchaseOrder';
import type { FinalReview, PurchaseLineDraft } from './types';

export const emptyOptions = (): PurchaseOrderOptions => ({
  production_tasks: [],
  suppliers: [],
  currencies: [],
  default_currency_id: null
});

/** 打样采购填写页的状态；采购单页面（task-order）也用其中的选项、明细和批量填写部分 */
export function useFormState() {
  const router = useRouter();
  const route = useRoute();
  const authStore = useAuthStore();

  const isSuperuser = computed(() => authStore.user?.is_superuser === true);
  const canAdd = computed(() => isSuperuser.value || authStore.hasPermission('procurement.add_purchaseorder'));
  const isDetailStep = computed(() => route.name === 'purchase-order-create-details');
  /** 采购单页面把这几项换成自己的判断 */
  const inTaskOrder: ComputedRef<boolean> = computed(() => false);
  const canCreateSupplier: ComputedRef<boolean> = computed(() => false);
  const canReadSupplierSheets = computed(
    () =>
      isSuperuser.value ||
      authStore.moduleCan('procurement.view_supplierpurchasesheet', 'procurement.view_purchaseorder')
  );

  const optionsLoading = ref(true);
  const sourceLoading = ref(false);
  const saving = ref(false);
  const loadError = ref('');
  const sourceError = ref('');
  /** 每次读取来源加一，回包时对不上就丢弃 */
  const sourceRequest = { id: 0 };

  const options = ref<PurchaseOrderOptions>(emptyOptions());
  const form = reactive({ currencyId: '' });
  const source = ref<PurchaseOrderSource | null>(null);
  const selectedSampleId = ref('');
  const sampleOptions = computed(() => options.value.sample_requests ?? []);
  const selectedSample = computed(() => sampleOptions.value.find(item => item.id === selectedSampleId.value) ?? null);
  const sourceBlockerMessage = computed(() =>
    [...new Set(source.value?.blockers.map(blocker => blocker.message))].join(' ')
  );

  const lines = ref<PurchaseLineDraft[]>([]);
  const bulkSupplierCategory = ref<string | null>(null);
  const bulkSupplierId = ref<string | null>(null);
  const bulkDeliveryDate = ref('');
  const finalReview = ref<FinalReview | null>(null);
  const canWriteLines: ComputedRef<boolean> = computed(() => Boolean(source.value?.can_create));

  return {
    router,
    route,
    canAdd,
    isDetailStep,
    inTaskOrder,
    canCreateSupplier,
    canReadSupplierSheets,
    optionsLoading,
    sourceLoading,
    saving,
    loadError,
    sourceError,
    sourceRequest,
    options,
    form,
    source,
    selectedSampleId,
    sampleOptions,
    selectedSample,
    sourceBlockerMessage,
    lines,
    bulkSupplierCategory,
    bulkSupplierId,
    bulkDeliveryDate,
    finalReview,
    canWriteLines
  };
}

export type FormState = ReturnType<typeof useFormState>;
