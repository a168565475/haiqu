import { computed, ref, watch } from 'vue';
import type { EditorGroup, PlanEntry } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';

interface PieceChoice {
  key: string;
  name: string;
  parent: string;
  attributes: string[];
  entries: Array<{ row: PlanEntry; group: EditorGroup }>;
}

function pieceAttributes(row: PlanEntry, unit: string) {
  const fabrics = row.component_source_materials || [];
  const component = row.component_material_selection_snapshot?.attributes || {};
  const extraSizes = [
    ...new Set(
      [component.size, component.specification].filter(
        value => value && value !== row.specification && value !== '未知' && value !== '—'
      )
    )
  ].sort();
  const fabricFields = ['name', 'fabric_spec', 'material', 'width', 'unit'] as const;
  return [
    row.specification?.trim() || '未知',
    unit,
    ...fabricFields.map(field => fabrics.map(source => source[field]).join(' / ')),
    !fabrics.length && row.fabric_material,
    !fabrics.length && row.fabric_specification,
    extraSizes.join(' / '),
    component.model,
    component.process
  ].map(value => (value ? String(value).trim() : ''));
}

/** 同名裁片只写出能把它们分开的那一项 */
function distinction(choice: PieceChoice, siblings: PieceChoice[]) {
  const peers = siblings.filter(other => other !== choice && other.name === choice.name);
  if (!peers.length) return '';
  const unique = choice.attributes.find(
    (value, index) => value && peers.every(other => other.attributes[index] !== value)
  );
  if (unique) return unique;
  return choice.attributes
    .filter((value, index) => value && peers.some(other => other.attributes[index] !== value))
    .join(' · ');
}

/** 丝印先选裁片：几款里同一块裁片只选一次 */
export function usePrintPieces(state: FormState, catalog: Catalog, lines: PlanLines) {
  const { entry, pending, locked, productSourceErrors } = state;
  const { selectedProductIds } = catalog;
  const { editorGroups, groupedPrinting, rowDisabled, rowUnit, selectPrintPiece } = lines;

  const pieceDialogOpen = ref(false);
  const pieceChanges = ref(new Map<string, boolean>());

  const printPieceChoices = computed(() => {
    const choices = new Map<string, PieceChoice>();
    for (const group of editorGroups.value) {
      const selectable = group.rows.filter(row => !rowDisabled(row, group) && Number(row.order_required) > 0);
      for (const row of selectable) {
        const name = row.part_name.trim();
        const parent = row.parent_name?.trim() || '';
        const attributes = pieceAttributes(row, rowUnit(row));
        // 选择的是各 BOM 中的对应裁片，款色和各自的物料编号不参与选择。
        const key = JSON.stringify([parent, name, attributes]);
        const choice = choices.get(key) ?? { key, name, parent, attributes, entries: [] };
        choice.entries.push({ row, group });
        choices.set(key, choice);
      }
    }
    return [...choices.values()];
  });

  const printChoiceParts = computed(() => {
    const parts = new Map<string, PieceChoice[]>();
    for (const choice of printPieceChoices.value) {
      const siblings = parts.get(choice.parent);
      if (siblings) siblings.push(choice);
      else parts.set(choice.parent, [choice]);
    }
    return Array.from(parts, ([parent, siblings]) => ({
      parent,
      choices: siblings.map(choice => {
        const detail = distinction(choice, siblings);
        const change = pieceChanges.value.get(choice.key);
        const checked = change ?? choice.entries.every(({ row }) => Boolean(row.quantity));
        const partial = change === undefined && !checked && choice.entries.some(({ row }) => Boolean(row.quantity));
        return {
          ...choice,
          checked,
          partial,
          label: detail ? `${choice.name} · ${detail}` : choice.name,
          bomCount: new Set(choice.entries.map(({ group }) => group.id)).size
        };
      })
    }));
  });

  const singlePrintPiece = computed(
    () =>
      groupedPrinting.value &&
      printPieceChoices.value.filter(choice => choice.entries.some(({ row }) => Number(row.quantity) > 0)).length === 1
  );
  const piecePickerVisible = computed(
    () =>
      pieceDialogOpen.value && !locked.value && !productSourceErrors.value.size && printPieceChoices.value.length > 0
  );

  function openPieceDialog() {
    pieceChanges.value.clear();
    pieceDialogOpen.value = true;
  }
  function closePieceDialog() {
    pieceDialogOpen.value = false;
  }
  function togglePiece(key: string, checked: boolean) {
    pieceChanges.value.set(key, checked);
  }
  function applyPrintPieces() {
    for (const choice of printPieceChoices.value) {
      const checked = pieceChanges.value.get(choice.key);
      if (checked !== undefined) {
        choice.entries
          .filter(({ row }) => Boolean(row.quantity) !== checked)
          .forEach(({ row, group }) => selectPrintPiece(row, checked, group.factories));
      }
    }
    pieceDialogOpen.value = false;
  }

  if (entry.printEntry) {
    watch(
      () => selectedProductIds.value.join(','),
      selection => {
        if (pending.value) return;
        if (!selection || !pieceDialogOpen.value) pieceChanges.value.clear();
        pieceDialogOpen.value = Boolean(selection);
      }
    );
  }

  return {
    pieceChanges,
    printPieceChoices,
    printChoiceParts,
    singlePrintPiece,
    piecePickerVisible,
    openPieceDialog,
    closePieceDialog,
    togglePiece,
    applyPrintPieces
  };
}

export type PrintPieces = ReturnType<typeof usePrintPieces>;
