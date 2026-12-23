import { computed } from 'vue';
import { groupFabricPlanRows } from '@/utils/fabricPlanGroups';
import { groupConfirmColumns, legacyConfirmColumns, partConfirmColumns, planColumns } from './plan-columns';
import type { EditorGroup, LineGroup, PlanColumn } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';

/** 计划明细表和确认表显示哪些行、哪些列 */
export function usePlanTable(state: FormState, catalog: Catalog, lines: PlanLines) {
  const { entry, pending, dialog, returnDate } = state;
  const { combined } = catalog;
  const { editorGroups, preparedGroups, fabricPlan, powderPlan, printPieces, partFlow, feesDeferred } = lines;

  /** 丝印只列已选的裁片；其余入口全部部位都列出 */
  const tableGroups = computed(() => {
    if (!entry.printEntry || (pending.value && !combined.value)) return editorGroups.value;
    return editorGroups.value
      .map(group => ({ ...group, rows: group.rows.filter(row => Number(row.quantity) > 0) }))
      .filter(group => !combined.value || group.rows.length || group.loadError);
  });

  function tableLines(groups: EditorGroup[]): LineGroup[] {
    const merged = fabricPlan.value ? groupFabricPlanRows(groups, returnDate.value) : [];
    const firstRows = new Map(merged.map(line => [line.row, line]));
    return groups
      .map(group => ({
        ...group,
        lines: group.rows
          .filter(row => !fabricPlan.value || firstRows.has(row))
          .map(row => ({ row, fabric: firstRows.get(row) }))
      }))
      .filter(group => group.lines.length || !group.rows.length || group.loadError);
  }
  const visibleGroups = computed(() => tableLines(tableGroups.value));
  const confirmGroups = computed(() => {
    if (dialog.value !== 'confirm' || !combined.value || powderPlan.value) return [];
    return tableLines(
      preparedGroups.value.map(group => ({ ...group, rows: group.rows.filter(row => Number(row.quantity) > 0) }))
    );
  });

  const hasPartProducts = computed(() => editorGroups.value.some(group => group.context?.part_flow));
  const mixedBomFormats = computed(
    () =>
      combined.value &&
      hasPartProducts.value &&
      editorGroups.value.some(group => group.context && !group.context.part_flow)
  );
  const columns = computed<PlanColumn[]>(() =>
    planColumns({
      cutting: entry.cutting,
      printPieces: printPieces.value,
      parts: combined.value ? hasPartProducts.value : partFlow.value,
      combined: combined.value,
      mixed: mixedBomFormats.value,
      fabricPlan: fabricPlan.value
    })
  );
  const powderColumns = computed(() =>
    columns.value.filter(column => !['product_label', 'product_color'].includes(column.key))
  );
  /** 喷塑几款同单用合计表的列，不走这里 */
  const confirmColumns = computed(() => {
    if (combined.value) return groupConfirmColumns(entry.printEntry);
    if (partFlow.value) return partConfirmColumns(printPieces.value, feesDeferred.value);
    return legacyConfirmColumns(entry.cutting, feesDeferred.value);
  });

  return {
    visibleGroups,
    confirmGroups,
    hasPartProducts,
    mixedBomFormats,
    columns,
    powderColumns,
    confirmColumns
  };
}

export type PlanTable = ReturnType<typeof usePlanTable>;
