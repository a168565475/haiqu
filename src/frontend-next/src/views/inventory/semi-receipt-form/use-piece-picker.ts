import { computed, ref } from 'vue';
import type { ComputedRef } from 'vue';
import { receiptPieceChoices } from '@/composables/useSemiReceiptColors';
import type { ReceiptDraft, ReceiptInputLine } from '@/composables/useSemiReceiptColors';

/** 裁片入库先勾这次交的裁片，同款不同颜色只勾一次 */
export function usePiecePicker(options: {
  drafts: ComputedRef<ReceiptDraft[]>;
  editable: () => boolean;
  applied: () => void;
}) {
  const { drafts, editable, applied } = options;
  const pieceDraft = ref<Set<string> | null>(null);
  const choicesByPiece = computed(() => receiptPieceChoices(drafts.value));
  const canPickPieces = computed(() => choicesByPiece.value.size > 1 && editable());

  const pieceGroups = computed(() => {
    const groups = new Map<string, Array<{ key: string; rows: ReceiptInputLine[] }>>();
    for (const [key, rows] of choicesByPiece.value) {
      const parent = rows[0]!.parent_part_name || '';
      const group = groups.get(parent) || [];
      group.push({ key, rows });
      groups.set(parent, group);
    }
    return Array.from(groups, ([parent, group]) => ({
      parent,
      choices: group.map(item => {
        const { part_name, specification, material, color } = item.rows[0]!.attributes;
        const peers = group.filter(other => other.rows[0]!.attributes.part_name === part_name);
        const label =
          peers.length === 1
            ? part_name
            : [part_name, specification, material, color, `第${peers.indexOf(item) + 1}项`].filter(Boolean).join(' · ');
        const selected = item.rows.filter(row => pieceDraft.value?.has(row.rowKey)).length;
        return {
          key: item.key,
          label,
          checked: selected === item.rows.length,
          partial: selected > 0 && selected < item.rows.length,
          bomCount: item.rows.length
        };
      })
    }));
  });
  const pickedPieceCount = computed(() =>
    pieceGroups.value.reduce(
      (count, group) => count + group.choices.filter(choice => choice.checked || choice.partial).length,
      0
    )
  );

  function openPieces() {
    if (!canPickPieces.value) return;
    pieceDraft.value = new Set(drafts.value.flatMap(draft => draft.lines).map(row => row.rowKey));
  }

  function togglePiece(key: string, checked: boolean) {
    for (const row of choicesByPiece.value.get(key) || []) {
      if (checked) pieceDraft.value?.add(row.rowKey);
      else pieceDraft.value?.delete(row.rowKey);
    }
  }

  function applyPieces() {
    if (!canPickPieces.value || !pieceDraft.value) return;
    for (const draft of drafts.value) draft.selectPieces(pieceDraft.value);
    pieceDraft.value = null;
    applied();
  }

  return {
    pieceDraft,
    choicesByPiece,
    canPickPieces,
    pieceGroups,
    pickedPieceCount,
    openPieces,
    togglePiece,
    applyPieces
  };
}
