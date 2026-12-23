import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { applySetPricing, orderSetQuantity } from '../purchaseSetPricing';
import type { SetPricingChange } from '../purchaseSetPricing';
import { sectionTitle } from './group-lines';
import { isPositiveDecimal } from './line-quantity';
import type { FormState } from './use-form-state';
import type { BulkTerms } from './use-bulk-terms';
import type { LineQuantity } from './use-line-quantity';

/** 分区选择和按套计价：两者都会改变哪些行一起算 */
export function useSections(state: FormState, quantity: LineQuantity, terms: BulkTerms) {
  const { isBatchMode, allLines, lines, group, selectedSections, sectionPickerOpen, bulkSupplierCategory } = state;

  const awaitingSection = computed(() => selectedSections.value?.length === 0);
  const sectionCounts = computed(() => {
    const counts = new Map<string, number>();
    if (!isBatchMode.value) return counts;
    for (const row of allLines.value) {
      const title = sectionTitle(row);
      counts.set(title, (counts.get(title) ?? 0) + 1);
    }
    return counts;
  });

  function refreshBulkTerms() {
    terms.refreshBulkSupplier();
    terms.refreshBulkDeliveryDate();
  }

  /** 同一套餐的部件是否被拆到选中与未选中两边 */
  function splitsSet(selection: string[]): boolean {
    const sets = new Map<string, boolean>();
    return allLines.value.some(row => {
      if (!row.set_pricing) return false;
      const key = row.set_pricing.anchor_id;
      const included = selection.includes(sectionTitle(row));
      if (sets.has(key) && sets.get(key) !== included) return true;
      sets.set(key, included);
      return false;
    });
  }

  function applySections(selection: string[] | null): void {
    if (selection && splitsSet(selection)) {
      ElMessage.warning('同一套餐的材料分布在多个分区，请一起选择或先拆开套餐。');
      return;
    }
    selectedSections.value = selection;
    sectionPickerOpen.value = false;
    if (bulkSupplierCategory.value !== '__all__' && !terms.bulkSupplierLines.value.length) {
      bulkSupplierCategory.value = null;
    }
    refreshBulkTerms();
  }

  const editingSetId = ref('');
  const setCandidates = computed(() => {
    if (!editingSetId.value) return [];
    return lines.value.map(line => {
      const quantityText = quantity.effectivePurchaseQuantity(line);
      return {
        ...line,
        quantityText,
        eligible: isPositiveDecimal(quantityText) && isPositiveDecimal(line.required_quantity || '')
      };
    });
  });
  const setSource = computed(() =>
    setCandidates.value.find(line => line.purchase_group_line_id === editingSetId.value)
  );
  const defaultSetQuantity = computed(() => orderSetQuantity(group.value));

  function saveSet(change: SetPricingChange): void {
    applySetPricing(lines.value, change);
    editingSetId.value = '';
    refreshBulkTerms();
  }

  return {
    awaitingSection,
    sectionCounts,
    applySections,
    editingSetId,
    setCandidates,
    setSource,
    defaultSetQuantity,
    saveSet
  };
}

export type Sections = ReturnType<typeof useSections>;
