import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import type { PurchaseOrderSupplierOption } from '@/types/purchaseOrder';
import type { SupplierCategory, SupplierDetail } from '@/types/supplier';
import { syncSetTerm } from '../purchaseSetPricing';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';

export function disablePastDeliveryDate(date: Date): boolean {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return date.getTime() < today.getTime();
}

/** 供应商和交期：按分类批量填，也可以逐行填；同一套餐的部件保持一致 */
export function useBulkTerms(state: FormState) {
  const { lines, options, canWriteLines, sourceLoading, canCreateSupplier } = state;
  const { bulkSupplierCategory, bulkSupplierId, bulkDeliveryDate } = state;

  const supplierCategories = computed(() => [...new Set(lines.value.map(line => line.category || '未分类'))]);
  const suppliersByCategory = computed(() => {
    const grouped = new Map<SupplierCategory, PurchaseOrderSupplierOption[]>();
    for (const supplier of options.value.suppliers) {
      for (const category of supplier.supplier_categories) {
        const suppliers = grouped.get(category);
        if (suppliers) suppliers.push(supplier);
        else grouped.set(category, [supplier]);
      }
    }
    return grouped;
  });
  const noMatchingSupplierText = computed(() =>
    canCreateSupplier.value
      ? '暂无匹配供应商，可点击“新建供应商”添加对应类别'
      : '暂无匹配供应商，请在供应商信息中维护对应类别'
  );
  const bulkSupplierLines = computed(() => {
    if (!bulkSupplierCategory.value) return [];
    return bulkSupplierCategory.value === '__all__'
      ? lines.value
      : lines.value.filter(line => (line.category || '未分类') === bulkSupplierCategory.value);
  });
  const bulkSupplierOptions = computed(() => {
    if (bulkSupplierCategory.value === '__all__') return options.value.suppliers;
    if (!bulkSupplierLines.value.length) return [];
    return options.value.suppliers.filter(supplier =>
      bulkSupplierLines.value.every(
        line =>
          line.suggested_supplier_category && supplier.supplier_categories.includes(line.suggested_supplier_category)
      )
    );
  });
  const bulkSupplierEmptyText = computed(() =>
    bulkSupplierLines.value.some(line => !line.suggested_supplier_category)
      ? '当前物料分类尚未对应供应商类别，请逐行选择供应商'
      : noMatchingSupplierText.value
  );

  const supplierName = (id: string) => options.value.suppliers.find(supplier => supplier.id === id)?.supplier_name;

  function lineSupplierOptions(line: PurchaseLineDraft): PurchaseOrderSupplierOption[] {
    const category = line.suggested_supplier_category;
    return category ? (suppliersByCategory.value.get(category) ?? []) : options.value.suppliers;
  }

  function refreshBulkSupplier(): void {
    const [first] = bulkSupplierLines.value;
    const same = first && bulkSupplierLines.value.every(line => line.supplier_id === first.supplier_id);
    bulkSupplierId.value = same ? first.supplier_id : null;
  }

  function refreshBulkDeliveryDate(): void {
    const [first] = lines.value;
    const same = first && lines.value.every(line => line.delivery_date === first.delivery_date);
    bulkDeliveryDate.value = same ? first.delivery_date : '';
  }

  function applyBulkSupplier(value: string | null): void {
    if (!canWriteLines.value || sourceLoading.value) return;
    if (value && !bulkSupplierOptions.value.some(supplier => supplier.id === value)) {
      refreshBulkSupplier();
      ElMessage.warning('该供应商不属于当前分类，请重新选择。');
      return;
    }
    for (const line of bulkSupplierLines.value) {
      line.supplier_id = value || null;
      syncSetTerm(lines.value, line, 'supplier_id');
    }
  }

  function applyBulkDeliveryDate(value: string | null): void {
    if (!canWriteLines.value || sourceLoading.value) return;
    for (const line of lines.value) line.delivery_date = value || '';
  }

  function onLineSupplierChange(line: PurchaseLineDraft): void {
    syncSetTerm(lines.value, line, 'supplier_id');
    refreshBulkSupplier();
  }

  function onLineDeliveryChange(line: PurchaseLineDraft): void {
    syncSetTerm(lines.value, line, 'delivery_date');
    refreshBulkDeliveryDate();
  }

  function addCreatedSupplier(supplier: SupplierDetail): void {
    if (supplier.is_disabled) return;
    const { id, supplier_number, supplier_name, supplier_categories, supplier_type } = supplier;
    options.value.suppliers.push({ id, supplier_number, supplier_name, supplier_categories, supplier_type });
  }

  return {
    supplierCategories,
    noMatchingSupplierText,
    bulkSupplierLines,
    bulkSupplierOptions,
    bulkSupplierEmptyText,
    supplierName,
    lineSupplierOptions,
    refreshBulkSupplier,
    refreshBulkDeliveryDate,
    applyBulkSupplier,
    applyBulkDeliveryDate,
    onLineSupplierChange,
    onLineDeliveryChange,
    addCreatedSupplier
  };
}

export type BulkTerms = ReturnType<typeof useBulkTerms>;
