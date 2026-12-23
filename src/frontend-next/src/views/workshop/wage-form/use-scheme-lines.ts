import { computed } from 'vue';
import { sumWageAmounts } from '@/utils/wageMoney';
import type { WorkCountingMode } from '@/types/workshopReporting';
import type { SchemeScope } from './use-scheme-scope';
import type { FormLine, Operation } from './wage-line';

/** 工价明细：新增行、选部位和裁片、判断是否填写过 */
export function useSchemeLines(scope: SchemeScope) {
  const { context, form, bomItemsForCraft, usesBomName, isCuttingCraft, selectedPlanCategory } = scope;

  const moneyTotal = computed(() =>
    sumWageAmounts(form.lines.filter(item => item.status === 'ACTIVE').map(item => item.declared_price))
  );

  function defaultCountingMode(): WorkCountingMode {
    const modes: Record<string, WorkCountingMode> = { METAL: 'PIECE', CUTTING: 'GROUP', SEWING: 'SET' };
    return modes[selectedPlanCategory.value] ?? 'ORDER';
  }

  function emptyLine(operation?: Operation): FormLine {
    return {
      bom_line_id: null,
      craft_id: form.craftIds[0] || '',
      operation_id: operation?.id || '',
      display_name: usesBomName.value ? '' : operation?.name || '',
      counting_mode: defaultCountingMode(),
      production_description: '',
      previous_price: null,
      revised_price: null,
      declared_price: '',
      status: 'ACTIVE',
      note: '',
      seededOperationId: operation?.id
    };
  }

  function addLine() {
    form.lines.push(emptyLine());
  }

  function removeLine(index: number) {
    form.lines.splice(index, 1);
  }

  const operationName = (id: string) => context.value?.operations.find(item => item.id === id)?.name;

  /** 方案带出的工序原样未动不算填写，提交时略过 */
  function lineStarted(line: FormLine) {
    if (!line.seededOperationId || line.seededOperationId !== line.operation_id || line.status !== 'ACTIVE')
      return true;
    if (line.bom_line_id || line.bom_line_ids?.length || line.previous_price || line.revised_price) return true;
    if ([line.declared_price, line.note, line.production_description].some(text => text.trim())) return true;
    return !usesBomName.value && line.display_name !== operationName(line.operation_id);
  }

  function operationChanged(line: FormLine) {
    const name = operationName(line.operation_id);
    line.work_item_id = undefined;
    if (name !== undefined && !usesBomName.value && !line.display_name) line.display_name = name;
  }

  function bomChanged(line: FormLine) {
    line.display_name = bomItemsForCraft.value.find(item => item.id === line.bom_line_id)?.label || '';
  }

  function bomLineId(componentIdentity: string | null | undefined) {
    return (context.value?.bom_items || []).find(item => item.component_identity === componentIdentity)?.id || null;
  }

  const selectedIds = (line: FormLine) => line.bom_line_ids ?? (line.bom_line_id ? [line.bom_line_id] : []);
  const cuttingChoices = computed(() => new Map(bomItemsForCraft.value.map(item => [item.id, item.cutting_choice])));

  function cuttingIds(line: FormLine) {
    return [...new Set(selectedIds(line).map(id => cuttingChoices.value.get(id)?.ids[0] ?? id))];
  }

  /** 同名不同规格的裁片合成一项；当前 BOM 已没有的旧裁片仍列出来 */
  function cuttingOptions(line: FormLine) {
    const current = bomItemsForCraft.value
      .filter(item => !item.cutting_choice || item.cutting_choice.ids[0] === item.id)
      .map(item => ({ id: item.id, label: item.cutting_choice?.label || item.display_label || item.label }));
    const removed = (line.savedCuttingComponents || [])
      .filter(item => !bomLineId(item.component_identity))
      .map(item => ({ id: item.component_identity, label: item.name }));
    return [...current, ...removed];
  }

  function cuttingChanged(line: FormLine, ids: string[]) {
    const previous = new Set(selectedIds(line));
    line.bom_line_id = null;
    line.bom_line_ids = ids.flatMap(id => {
      const group = cuttingChoices.value.get(id)?.ids ?? [id];
      // 修改旧工价时，保留原先只选了部分款色的范围，重新勾选才带入全部
      const kept = group.filter(source => previous.has(source));
      return kept.length ? kept : group;
    });
    line.counting_mode = 'GROUP';
    line.work_item_id = undefined;
    line.display_name = '';
  }

  const countingModeText = (line: FormLine) =>
    !isCuttingCraft.value || line.counting_mode === 'GROUP' ? '按套' : '按片';

  return {
    moneyTotal,
    emptyLine,
    addLine,
    removeLine,
    operationName,
    lineStarted,
    operationChanged,
    bomChanged,
    bomLineId,
    cuttingIds,
    cuttingOptions,
    cuttingChanged,
    countingModeText
  };
}

export type SchemeLines = ReturnType<typeof useSchemeLines>;
