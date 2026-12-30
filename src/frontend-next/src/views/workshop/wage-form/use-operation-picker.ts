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
  /** 加一就展开“部位”下拉 */
  const partRequest = ref(0);
  /** 加一就打开当前方案的编辑窗口 */
  const editRequest = ref(0);
  /** 编辑窗口开着时，新建工价的引导先停下 */
  const editingScheme = ref(false);
  const allowed = (code: string) => Boolean(auth.user?.is_superuser) || auth.hasPermission(`workshop_config.${code}`);
  const canEditOperations = computed(() => allowed('add_operation') && allowed('change_operation'));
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
    if (scope.picksParts.value && !form.partIds.length) {
      ElMessage.warning('请先选这次做哪几个部位。');
      return;
    }
    operationManagerVisible.value = true;
  }

  /** 选了方案就直接改它；没选先去选，管材工序不分方案 */
  function editOperations() {
    const chosen = isMetalWorkshop.value || form.operationProductName;
    if (!selectedCraftId.value || !chosen || !canEditOperations.value) openOperationManager();
    else editRequest.value += 1;
  }

  /** 新建时范围一选定就直接打开选择窗口 */
  function openNewWagePicker() {
    if (isChange.value || !scope.scheduleProduct.value || !scope.selectedCraft.value) return;
    if (isMetalWorkshop.value) {
      openMetalOperationPicker();
      return;
    }
    // 部位不止一个时先选部位，选完再接着选方案
    if (scope.picksParts.value && !form.partIds.length) {
      if (bomItemsForCraft.value.length !== 1) {
        partRequest.value += 1;
        return;
      }
      form.partIds = [bomItemsForCraft.value[0]!.id];
    }
    if (allowed('view_operation')) openOperationManager();
  }

  /** 部位选完、方案还没选，接着选方案 */
  function partsPicked() {
    if (form.partIds.length && !form.operationProductName && allowed('view_operation')) openOperationManager();
  }

  function selectOperationScheme(name: string) {
    form.operationProductName = name;
    operationManagerVisible.value = false;
  }

  /** 方案存完停在原页，只把工序和工价更新过来 */
  async function refreshOperations(name: string) {
    try {
      context.value = await scope.readContext(form.scheduleProductId || undefined);
      const current = !isChange.value && !isMetalWorkshop.value && name === form.operationProductName;
      if (current) lines.reseed();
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
    partsPicked,
    partRequest,
    selectOperationScheme,
    refreshOperations,
    editOperations,
    editRequest,
    editingScheme,
    canEditOperations
  };
}

export type OperationPicker = ReturnType<typeof useOperationPicker>;
