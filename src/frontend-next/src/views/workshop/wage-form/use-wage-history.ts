import { ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { fetchWageSchemeHistory } from '@/api/workshopReporting';
import type { WageScheme, WageSchemeLine } from '@/types/workshopReporting';
import { wageActionError } from '../wage-list/scheme-display';
import type { SchemeLines } from './use-scheme-lines';
import type { SchemeScope } from './use-scheme-scope';
import { historyBomOption } from './wage-line';
import type { FormLine } from './wage-line';

/** 引用同车间已批准的历史工价 */
export function useWageHistory(scope: SchemeScope, lines: SchemeLines) {
  const { form, isMetalWorkshop, usesBomName, bomItemsForCraft } = scope;
  const historyVisible = ref(false);
  const historyLoading = ref(false);
  const historyRows = ref<WageScheme[]>([]);
  let historyRequestSequence = 0;

  async function openHistory() {
    if (!form.workshopId) {
      ElMessage.warning('请先选择当前车间。');
      return;
    }
    const { workshopId } = form;
    historyRequestSequence += 1;
    const current = historyRequestSequence;
    historyRows.value = [];
    historyVisible.value = true;
    historyLoading.value = true;
    try {
      const result = await fetchWageSchemeHistory({ workshop_id: workshopId, page: 1, page_size: 100 });
      if (current === historyRequestSequence && workshopId === form.workshopId) {
        historyRows.value = result.data.filter(item => item.workshop.id === workshopId);
      }
    } catch (error) {
      if (current === historyRequestSequence) ElMessage.error(wageActionError(error));
    } finally {
      if (current === historyRequestSequence) historyLoading.value = false;
    }
  }

  function matchesScope(item: WageScheme) {
    const selectedCraftIds = new Set(form.craftIds);
    const sameCrafts =
      item.crafts.length === selectedCraftIds.size && item.crafts.every(craft => selectedCraftIds.has(craft.id));
    const sameOperationProduct = isMetalWorkshop.value || item.operation_product_name === form.operationProductName;
    return item.workshop.id === form.workshopId && sameCrafts && sameOperationProduct;
  }

  async function confirmReplace() {
    try {
      await ElMessageBox.confirm(
        `引用后将替换当前 ${form.lines.length} 条工价明细，此操作尚未保存。是否继续？`,
        '确认替换明细',
        { type: 'warning', confirmButtonText: '继续引用', cancelButtonText: '取消' }
      );
      return true;
    } catch {
      return false;
    }
  }

  /** 历史的申报工价同时作为以往工价带入 */
  function historyLine(line: WageSchemeLine): FormLine {
    const option = usesBomName.value ? historyBomOption(line, bomItemsForCraft.value) : undefined;
    const group = line.cutting_components || [];
    return {
      bom_line_id: group.length ? null : option?.id || null,
      ...(group.length
        ? {
            savedCuttingComponents: group,
            bom_line_ids: group.map(item => lines.bomLineId(item.component_identity) || item.component_identity)
          }
        : {}),
      craft_id: line.craft_id,
      operation_id: line.operation_id,
      display_name: option?.label || line.display_name,
      counting_mode: line.counting_mode,
      production_description: line.production_description,
      previous_price: line.declared_price,
      revised_price: null,
      declared_price: line.declared_price,
      status: 'ACTIVE',
      note: line.note
    };
  }

  async function useHistory(item: WageScheme) {
    if (!matchesScope(item)) {
      ElMessage.warning('该历史方案的车间、工艺或工价方案与当前范围不匹配，不能直接引用。');
      return;
    }
    if (form.lines.some(lines.lineStarted) && !(await confirmReplace())) return;
    form.historySourceSchemeId = item.id;
    form.lines = item.lines.filter(line => line.status === 'ACTIVE').map(historyLine);
    historyVisible.value = false;
    const unmatched = usesBomName.value ? form.lines.filter(line => scope.requiredQuantity(line) === null).length : 0;
    if (unmatched) {
      ElMessage.warning(`已引用工价，${unmatched} 条名称 / 部位未能唯一对应当前 BOM，请手动选择后再提交。`);
    } else ElMessage.success('已引用历史工价，核对后即可提交。');
  }

  watch(
    () => form.workshopId,
    () => {
      historyRequestSequence += 1;
      historyRows.value = [];
      historyVisible.value = false;
      historyLoading.value = false;
      form.historySourceSchemeId = null;
    }
  );

  return { historyVisible, historyLoading, historyRows, openHistory, useHistory };
}
