import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchVersionedPurchaseOrder } from '@/api/purchaseOrders';
import type {
  PurchaseOrderBomOption,
  PurchaseOrderProductSource,
  PurchaseOrderProductionTaskOption,
  PurchaseOrderSourceBlocker
} from '@/types/purchaseOrder';
import { apiErrorMessage } from './order-form-error';
import type { FormState } from './use-form-state';
import { hasPurchaseDemand } from './use-source';

export function productColorText(product: PurchaseOrderProductSource): string {
  return (
    [product.color_card, product.color_name, product.color_code]
      .map(value => value.trim())
      .filter(value => value && value !== '/')
      .join(' · ') || '—'
  );
}

export function sourceQuantityText(task: PurchaseOrderProductionTaskOption): string {
  if (task.source_type === 'SAMPLE') return `${task.demand_count || 0} 项采购需求`;
  const remaining = task.remaining_product_count ?? task.product_count;
  if (!remaining && task.unstarted_purchase_groups?.length) {
    return `${task.unstarted_purchase_groups.length} 张需求待填写`;
  }
  return `${remaining} 项待采购产品`;
}

function demandBlocker(option: PurchaseOrderBomOption): PurchaseOrderSourceBlocker | undefined {
  if (option.existing_purchase_group_id) {
    return {
      code: 'PURCHASE_GROUP_EXISTS',
      message: '',
      existing_purchase_group_id: option.existing_purchase_group_id
    };
  }
  return option.blockers?.find(item => item.existing_purchase_group_id || item.existing_purchase_order_id);
}

/** 选中订单后勾选产品，以及进入已经建好的采购需求 */
export function useProductSelection(state: FormState) {
  const { route, router, source, sourceLoading, saving, sourceError, selectedTask, isSampleSource } = state;
  const { selectedTaskId, selectedBomIds, selectedBomId, lines } = state;

  const sourceTypeLabel = computed(() => (isSampleSource.value ? '打样单' : '生产订单'));
  const selectedProducts = computed(() => source.value?.production_task?.products || []);
  const selectedBom = computed(
    () => source.value?.bom_options.find(item => item.bom_id === selectedBomId.value) || null
  );
  const selectedProduct = computed(
    () => selectedProducts.value.find(item => item.id === selectedBom.value?.product_line_id) || null
  );
  const selectedBomSources = computed(() =>
    selectedBomIds.value.map(bom_id => {
      const option = source.value?.bom_options.find(item => item.bom_id === bom_id);
      const fallback = source.value?.selected_bom_id === bom_id ? source.value.source_revision : '';
      return { bom_id, source_revision: option?.source_revision || fallback };
    })
  );
  const productRows = computed(() => {
    const bomOptions = new Map(source.value?.bom_options.map(option => [option.product_line_id, option]));
    return selectedProducts.value.flatMap(product => {
      const option = bomOptions.get(product.id);
      if (hasPurchaseDemand(option)) return [];
      return [
        {
          product,
          option,
          available: Boolean(option?.can_create),
          checked: selectedBomIds.value.includes(option?.bom_id || '')
        }
      ];
    });
  });
  const unstartedGroups = computed(() =>
    (selectedTask.value?.unstarted_purchase_groups ?? []).map(group => {
      const names = (source.value?.bom_options ?? [])
        .filter(option => option.existing_purchase_group_id === group.id)
        .map(option => [option.product_name, option.product_color].filter(Boolean).join(' · '));
      return { ...group, products: [...new Set(names)].filter(Boolean).join('、') };
    })
  );
  const existingSourceBlocker = computed(() =>
    source.value?.blockers.find(blocker => ['PURCHASE_GROUP_EXISTS', 'PURCHASE_ORDER_EXISTS'].includes(blocker.code))
  );
  /** 只在从跟踪或通知带来源进入时显示，平时不出现已建需求的入口 */
  const existingGroupLinks = computed(() => {
    if (!route.query.production_task_id || route.query.production_task_id !== selectedTaskId.value) return [];
    const links = new Map<string, { id: string; label: string; blocker: PurchaseOrderSourceBlocker }>();
    for (const option of source.value?.bom_options || []) {
      const wanted = !route.query.bom_id || route.query.bom_id === option.bom_id;
      const blocker = wanted ? demandBlocker(option) : undefined;
      const id = blocker?.existing_purchase_group_id || blocker?.existing_purchase_order_id;
      if (blocker && id && !links.has(id)) {
        links.set(id, { id, label: `进入已有采购需求 · ${option.product_color || option.product_name}`, blocker });
      }
    }
    if (links.size || !existingSourceBlocker.value) return [...links.values()];
    return [{ id: 'existing', label: '进入已有采购需求', blocker: existingSourceBlocker.value }];
  });
  const canContinueToDetails = computed(() => {
    if (!selectedTaskId.value) return false;
    if (isSampleSource.value) return Boolean(source.value?.can_create && lines.value.length);
    return Boolean(selectedBomSources.value.length && selectedBomSources.value.every(item => item.source_revision));
  });

  function handleProductSelection(option?: PurchaseOrderBomOption): void {
    const busy = sourceLoading.value || saving.value;
    if (busy || !option?.bom_id || !option.can_create || hasPurchaseDemand(option)) return;
    const bomId = option.bom_id;
    selectedBomIds.value = selectedBomIds.value.includes(bomId)
      ? selectedBomIds.value.filter(id => id !== bomId)
      : [...selectedBomIds.value, bomId];
    sourceError.value = '';
  }

  async function purchaseGroupOf(blocker: PurchaseOrderSourceBlocker) {
    if (blocker.existing_purchase_group_id) return blocker.existing_purchase_group_id;
    if (!blocker.existing_purchase_order_id) return null;
    return (await fetchVersionedPurchaseOrder(blocker.existing_purchase_order_id)).data.purchase_group_id;
  }

  async function openExistingGroup(blocker = existingSourceBlocker.value): Promise<void> {
    if (!blocker) return;
    try {
      const id = await purchaseGroupOf(blocker);
      if (id) await router.push({ name: 'purchase-group-detail', params: { id } });
      else ElMessage.warning('该来源没有可读取的采购需求归属，请联系管理员核对。');
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, '采购需求归属读取失败。'));
    }
  }

  const fillUnstartedGroup = (groupId: string) => router.push({ name: 'purchase-batch-create', params: { groupId } });

  return {
    sourceTypeLabel,
    selectedProduct,
    selectedBomSources,
    productRows,
    unstartedGroups,
    existingGroupLinks,
    canContinueToDetails,
    handleProductSelection,
    openExistingGroup,
    fillUnstartedGroup
  };
}

export type ProductSelection = ReturnType<typeof useProductSelection>;
