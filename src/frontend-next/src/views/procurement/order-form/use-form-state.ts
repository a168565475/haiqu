import { computed, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import type {
  PurchaseBatchType,
  PurchaseOrderOptions,
  PurchaseOrderProductionTaskOption,
  PurchaseOrderSource
} from '@/types/purchaseOrder';
import { sectionTitle } from './group-lines';
import type { FinalBatchReview, PendingSupplierBatch, PurchaseLineDraft, SupplierBatchReview } from './types';

export const emptyOptions = (): PurchaseOrderOptions => ({
  production_tasks: [],
  suppliers: [],
  currencies: [],
  default_currency_id: null
});

/** 采购填写页共用的状态。三个入口：选来源、按来源填明细、在采购需求里新增批次 */
export function useFormState() {
  const router = useRouter();
  const route = useRoute();
  const authStore = useAuthStore();

  const isSuperuser = computed(() => authStore.user?.is_superuser === true);
  const can = (permission: string) => isSuperuser.value || authStore.hasPermission(permission);
  const canAdd = computed(() => can('procurement.add_purchaseorder'));
  const isBatchMode = computed(() => route.name === 'purchase-batch-create');
  const isDetailStep = computed(() => route.name === 'purchase-order-create-details' || isBatchMode.value);
  const canCreateSupplier = computed(
    () => isBatchMode.value && can('procurement.view_supplier') && can('procurement.add_supplier')
  );
  const canReadSupplierSheets = computed(
    () =>
      isSuperuser.value ||
      authStore.moduleCan('procurement.view_supplierpurchasesheet', 'procurement.view_purchaseorder')
  );
  const canSubmitSupplierBatch = computed(
    () =>
      isBatchMode.value &&
      (isSuperuser.value ||
        (canAdd.value &&
          authStore.hasPermission('procurement.submit_purchaseorder') &&
          authStore.hasPermission('procurement.view_purchaseorder') &&
          authStore.moduleCan('access_control.generate_purchasesheets', 'procurement.add_purchaseorder')))
  );

  const optionsLoading = ref(true);
  const sourceLoading = ref(false);
  const saving = ref(false);
  const loadError = ref('');
  const sourceError = ref('');
  const preselectionError = ref('');
  /** 每次读取来源加一，回包时对不上就丢弃 */
  const sourceRequest = { id: 0 };

  const options = ref<PurchaseOrderOptions>(emptyOptions());
  const form = reactive({ currencyId: '' });
  const sourceTypeFilter = ref<'ALL' | 'PRODUCTION' | 'SAMPLE'>('ALL');
  const source = ref<PurchaseOrderSource | null>(null);
  const selectedTaskId = ref('');
  const selectedBomIds = ref<string[]>([]);

  const sourceOptions = computed<PurchaseOrderProductionTaskOption[]>(() =>
    [
      ...options.value.production_tasks.map(item => ({
        ...item,
        source_type: 'PRODUCTION' as const,
        source_number: item.task_number
      })),
      ...(options.value.sample_requests || []).map(item => ({
        ...item,
        source_id: item.id,
        id: `sample:${item.id}`,
        task_number: item.source_number,
        order_number: ''
      }))
    ].sort((left, right) => Number(right.can_create) - Number(left.can_create))
  );
  const selectedTask = computed<Partial<PurchaseOrderProductionTaskOption> | null>(() => {
    const option = sourceOptions.value.find(item => item.id === selectedTaskId.value);
    if (option) return option;
    const task = source.value?.production_task;
    return task && task.id === selectedTaskId.value
      ? { ...task, source_type: 'PRODUCTION', source_number: task.task_number }
      : null;
  });
  const isSampleSource = computed(() => selectedTask.value?.source_type === 'SAMPLE');
  const selectedBomId = computed(() => (selectedBomIds.value.length === 1 ? selectedBomIds.value[0] : ''));
  const sourceBlockerMessage = computed(() =>
    [...new Set(source.value?.blockers.map(blocker => blocker.message))].join(' ')
  );

  // 加载、续填保留全部行，表格操作、校验和本次提交只使用选中分区的行。
  const allLines = ref<PurchaseLineDraft[]>([]);
  // null 表示全部（含旧草稿），[] 表示还没选分区。
  const selectedSections = ref<string[] | null>(null);
  const sectionPickerOpen = ref(false);
  const lines = computed(() => {
    const selection = selectedSections.value;
    return selection ? allLines.value.filter(row => selection.includes(sectionTitle(row))) : allLines.value;
  });
  const bulkSupplierCategory = ref<string | null>(null);
  const bulkSupplierId = ref<string | null>(null);
  const bulkDeliveryDate = ref('');

  const group = ref<PurchaseGroup | null>(null);
  const groupEtag = ref('');
  const batchSessionId = computed(() =>
    typeof route.query.batch_session_id === 'string' ? route.query.batch_session_id : undefined
  );
  const currentBatchNumber = ref<number | null>(null);
  const displayedBatchNumber = computed(() => currentBatchNumber.value ?? group.value?.batch_page?.next_batch_number);
  const batchType = ref<PurchaseBatchType>('NORMAL');
  const batchConflict = ref('');
  /** 创建批次的幂等号：内容没变就沿用，内容变了换新的 */
  const batchRequest = { id: '', signature: '' };
  /** 本次会话里已买足、不再显示的需求行 */
  const fulfilledSupplierLineIds = new Set<string>();
  const savedSupplierOrders = computed(() => group.value?.batch_page?.draft_orders ?? []);
  const supplierBatchReview = ref<SupplierBatchReview | null>(null);
  const pendingSupplierBatch = ref<PendingSupplierBatch | null>(null);
  const lastSupplierBatch = ref<{ number: number; supplierName: string; lineCount: number } | null>(null);
  const finalBatchReview = ref<FinalBatchReview | null>(null);

  const canWriteLines = computed(() =>
    isBatchMode.value
      ? Boolean(
          group.value &&
          !group.value.combined_into_group_id &&
          group.value.progress.status !== 'UNKNOWN' &&
          !saving.value &&
          !pendingSupplierBatch.value
        )
      : Boolean(source.value?.can_create)
  );

  return {
    router,
    route,
    canAdd,
    isBatchMode,
    isDetailStep,
    canCreateSupplier,
    canReadSupplierSheets,
    canSubmitSupplierBatch,
    optionsLoading,
    sourceLoading,
    saving,
    loadError,
    sourceError,
    preselectionError,
    sourceRequest,
    options,
    form,
    sourceTypeFilter,
    source,
    selectedTaskId,
    selectedBomIds,
    sourceOptions,
    selectedTask,
    isSampleSource,
    selectedBomId,
    sourceBlockerMessage,
    allLines,
    selectedSections,
    sectionPickerOpen,
    lines,
    bulkSupplierCategory,
    bulkSupplierId,
    bulkDeliveryDate,
    group,
    groupEtag,
    batchSessionId,
    currentBatchNumber,
    displayedBatchNumber,
    batchType,
    batchConflict,
    batchRequest,
    fulfilledSupplierLineIds,
    savedSupplierOrders,
    supplierBatchReview,
    pendingSupplierBatch,
    lastSupplierBatch,
    finalBatchReview,
    canWriteLines
  };
}

export type FormState = ReturnType<typeof useFormState>;
