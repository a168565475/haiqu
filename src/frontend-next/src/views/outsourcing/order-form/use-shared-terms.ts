import { computed, nextTick } from 'vue';
import { wholeTubeQuantity } from '@/utils/tubeOutsourcing';
import type { PlanEntry } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FieldFocus } from './use-field-focus';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';

/** 工具栏上的统一加工厂和统一预计回货日期 */
export function useSharedTerms(state: FormState, parts: { catalog: Catalog; lines: PlanLines; focus: FieldFocus }) {
  const { rows, defaultFactory, returnDate } = state;
  const { combined, productGroups } = parts.catalog;
  const { editorGroups, lineDate, rowDisabled } = parts.lines;

  const hasQuantity = (row: PlanEntry) => (wholeTubeQuantity(row.quantity) || 0) > 0;
  const entered = computed(() => rows.value.filter(hasQuantity));
  const planEntries = computed(() =>
    combined.value ? productGroups.value.flatMap(({ draft }) => (draft?.rows ?? []).filter(hasQuantity)) : entered.value
  );

  /** 各行一致才显示，不一致留空 */
  function sharedLineValue(read: (row: PlanEntry) => string, preset: string) {
    const [first] = planEntries.value;
    if (!first) return preset;
    const value = read(first);
    return planEntries.value.every(row => read(row) === value) ? value : '';
  }
  const sharedFactory = computed(() => sharedLineValue(row => row.factoryId, defaultFactory.value));
  const sharedDate = computed(() => sharedLineValue(lineDate, returnDate.value));

  const commonFactories = computed(() => {
    const groups = editorGroups.value.filter(group => group.context?.ready);
    return (groups[0]?.factories || []).filter(factory =>
      groups.every(group => group.factories.some(item => item.id === factory.id))
    );
  });

  function eachEditableRow(apply: (row: PlanEntry) => void) {
    for (const group of editorGroups.value) {
      group.rows.filter(row => !rowDisabled(row, group)).forEach(apply);
    }
  }
  function applyDefaultFactory(value: string) {
    defaultFactory.value = value || '';
    eachEditableRow(row => {
      row.factoryId = Number(row.quantity) > 0 ? defaultFactory.value : '';
    });
    if (value) parts.focus.focusReturnDate();
  }
  function applyDefaultDate(value: string | null) {
    returnDate.value = value || '';
    eachEditableRow(row => {
      row.returnDate = null;
    });
    if (value) nextTick(parts.focus.focusFirstPrice);
  }

  return {
    entered,
    planEntries,
    sharedFactory,
    sharedDate,
    commonFactories,
    applyDefaultFactory,
    applyDefaultDate
  };
}

export type SharedTerms = ReturnType<typeof useSharedTerms>;
