import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useAuthStore } from '@/stores/auth';
import { wageActionError } from '../wage-list/scheme-display';
import type { SchemeLines } from './use-scheme-lines';
import type { SchemeScope } from './use-scheme-scope';

const metalOperationKey = (bomLineId: string, operationId: string) => `${bomLineId}:${operationId}`;

/** 两个选择窗口：金工按管材勾工序，其他车间选工价方案并维护工序 */
export function useOperationPicker(scope: SchemeScope, lines: SchemeLines) {
  const { form, context, isChange, isMetalWorkshop, selectedCraftId, bomItemsForCraft } = scope;
  const auth = useAuthStore();

  const operationManagerVisible = ref(false);
  const metalOperationPickerVisible = ref(false);
  const selectedMetalOperationKeys = ref(new Set<string>());
  const metalOperationOptions = computed(() =>
    isMetalWorkshop.value ? scope.operationOptions(selectedCraftId.value) : []
  );
  const existingMetalOperationKeys = computed(
    () =>
      new Set(
        form.lines.flatMap(line => (line.bom_line_id ? [metalOperationKey(line.bom_line_id, line.operation_id)] : []))
      )
  );

  function openMetalOperationPicker() {
    selectedMetalOperationKeys.value.clear();
    metalOperationPickerVisible.value = true;
  }

  function toggleMetalOperation(key: string) {
    const selected = selectedMetalOperationKeys.value;
    if (selected.has(key)) selected.delete(key);
    else selected.add(key);
  }

  function addMetalOperationLines() {
    const existing = existingMetalOperationKeys.value;
    const added = bomItemsForCraft.value.flatMap(pipe =>
      metalOperationOptions.value
        .map(operation => ({ operation, key: metalOperationKey(pipe.id, operation.id) }))
        .filter(({ key }) => selectedMetalOperationKeys.value.has(key) && !existing.has(key))
        .map(({ operation }) => ({
          ...lines.emptyLine(),
          bom_line_id: pipe.id,
          display_name: pipe.label,
          operation_id: operation.id
        }))
    );
    form.lines.push(...added);
    metalOperationPickerVisible.value = false;
  }

  function openOperationManager() {
    if (!form.workshopId || !selectedCraftId.value) {
      ElMessage.warning('请先选择车间和工艺。');
      return;
    }
    operationManagerVisible.value = true;
  }

  /** 新建时范围一选定就直接打开选择窗口 */
  function openNewWagePicker() {
    if (isChange.value || !scope.scheduleProduct.value || !scope.selectedCraft.value) return;
    if (isMetalWorkshop.value) openMetalOperationPicker();
    else if (auth.user?.is_superuser || auth.hasPermission('workshop_config.view_operation')) openOperationManager();
  }

  function selectOperationScheme(name: string) {
    form.operationProductName = name;
    operationManagerVisible.value = false;
  }

  async function refreshOperationsAfterSave(closeManager = true) {
    try {
      context.value = await scope.readContext(form.scheduleProductId || undefined);
      if (closeManager) operationManagerVisible.value = false;
    } catch (error) {
      ElMessage.error(wageActionError(error));
    }
  }

  return {
    operationManagerVisible,
    metalOperationPickerVisible,
    selectedMetalOperationKeys,
    metalOperationOptions,
    existingMetalOperationKeys,
    metalOperationKey,
    openMetalOperationPicker,
    toggleMetalOperation,
    addMetalOperationLines,
    openOperationManager,
    openNewWagePicker,
    selectOperationScheme,
    refreshOperationsAfterSave
  };
}

export type OperationPicker = ReturnType<typeof useOperationPicker>;
