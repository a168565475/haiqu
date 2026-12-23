import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { saveSupplierPurchaseSheetDisplay } from '@/api/purchaseOrders';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import { isVersionConflict, sheetErrorMessage } from './sheet-text';

interface DisplayContext {
  sheet: Ref<SupplierPurchaseSheet | null>;
  etag: Ref<string>;
  editable: Ref<boolean>;
  busy: Ref<boolean>;
  reload: () => Promise<void>;
  refreshPreview: () => Promise<void>;
}

/** 在合同原格里直接填写。只保存改过的格子，不改采购数量和金额 */
export function useSheetDisplay({ sheet, etag, editable, busy, reload, refreshPreview }: DisplayContext) {
  const cellChanges = ref<Record<string, string>>({});
  /** 保存后恢复成原表内容的格子 */
  const restoredCells = ref(new Set<string>());
  const selectedCell = ref('');
  const displayError = ref('');
  const displayConflict = ref(false);

  const selectedSavedCell = computed(() =>
    Object.hasOwn(sheet.value?.content_snapshot.display_cells ?? {}, selectedCell.value)
  );
  const pendingDisplayChanges = computed(
    () => displayConflict.value || restoredCells.value.size > 0 || Object.keys(cellChanges.value).length > 0
  );

  function resetDisplayChanges() {
    displayError.value = '';
    displayConflict.value = false;
    cellChanges.value = {};
    restoredCells.value.clear();
    selectedCell.value = '';
  }

  function toggleCellRestore() {
    if (!editable.value || !selectedSavedCell.value || busy.value) return;
    if (!displayConflict.value) displayError.value = '';
    if (restoredCells.value.has(selectedCell.value)) restoredCells.value.delete(selectedCell.value);
    else restoredCells.value.add(selectedCell.value);
  }

  function changeCell(address: string, value: string, original: string) {
    if (!editable.value || busy.value) return;
    if (!displayConflict.value) displayError.value = '';
    const others = Object.entries(cellChanges.value).filter(([key]) => key !== address);
    cellChanges.value = Object.fromEntries(value === original ? others : [...others, [address, value]]);
  }

  async function saveDisplay() {
    if (!sheet.value || !editable.value || displayConflict.value || !pendingDisplayChanges.value) return;
    displayError.value = '';
    const { id, content_snapshot: content } = sheet.value;
    const displayCells = Object.fromEntries(
      Object.entries({ ...content.display_cells, ...cellChanges.value }).filter(
        ([address]) => !restoredCells.value.has(address)
      )
    );
    try {
      const result = await saveSupplierPurchaseSheetDisplay(id, displayCells, etag.value);
      if (sheet.value?.id !== id) return;
      sheet.value = result.data;
      etag.value = result.etag;
      resetDisplayChanges();
      ElMessage.success('采购表已保存。');
      await refreshPreview();
    } catch (error) {
      if (sheet.value?.id !== id) return;
      displayConflict.value = isVersionConflict(error);
      displayError.value = displayConflict.value
        ? '采购表已有更新，当前输入已保留。取消后可重新核对最新版本。'
        : sheetErrorMessage(error, '采购表保存失败，请重试。');
    }
  }

  async function cancelDisplay() {
    if (displayConflict.value) await reload();
    else resetDisplayChanges();
  }

  return {
    cellChanges,
    restoredCells,
    selectedCell,
    selectedSavedCell,
    displayError,
    displayConflict,
    pendingDisplayChanges,
    resetDisplayChanges,
    toggleCellRestore,
    changeCell,
    saveDisplay,
    cancelDisplay
  };
}
