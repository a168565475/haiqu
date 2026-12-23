import type { ChangeKind } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FieldFocus } from './use-field-focus';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';
import type { PlanSources } from './use-plan-sources';
import type { PrintPieces } from './use-print-pieces';

interface SelectionParts {
  catalog: Catalog;
  lines: PlanLines;
  pieces: PrintPieces;
  focus: FieldFocus;
  sources: PlanSources;
}

/** 更换任务和增减产品；会丢掉已填内容时先确认 */
export function usePlanSelection(state: FormState, parts: SelectionParts) {
  const { session, taskId, productId, productIds, rows, context, defaultFactory, dialog, error } = state;
  const { pendingChange, proposedProductIds, productDrafts, productRequests, productSourceErrors } = state;
  const { formLocked, locked } = state;
  const { products, productGroups, productPicker, selectedProductIds } = parts.catalog;
  const { rowEdited } = parts.lines;
  const { displayProduct, loadPlanProduct, loadSource } = parts.sources;

  function applyProductSelection(ids: string[]) {
    dialog.value = '';
    error.value = '';
    const previous = selectedProductIds.value;
    previous
      .filter(id => !ids.includes(id))
      .forEach(id => {
        productRequests.value.delete(id);
        productSourceErrors.value.delete(id);
        productDrafts.value.delete(id);
      });
    productIds.value = ids;
    const lastAdded = ids.filter(id => !previous.includes(id)).at(-1);
    const kept = ids.includes(productId.value) ? productId.value : ids[0];
    productId.value = lastAdded || kept || '';
    displayProduct();
    ids
      .filter(
        id => !productDrafts.value.has(id) && !productRequests.value.has(id) && !productSourceErrors.value.has(id)
      )
      .forEach(id => loadPlanProduct(id));
  }

  function selectProducts(value: string[]) {
    if (formLocked.value) return;
    const ids = value.filter(id => products.value.some(item => item.id === id));
    const removingEdits = productGroups.value.some(
      group => !ids.includes(group.id) && group.draft?.rows.some(rowEdited)
    );
    if (removingEdits) {
      proposedProductIds.value = ids;
      dialog.value = 'removeProducts';
    } else applyProductSelection(ids);
  }

  // 确认框关闭时会恢复原焦点，等它关闭后再展开新任务的产品。
  function onChangeDialogClosed() {
    if (!session.openProductAfterClose) return;
    session.openProductAfterClose = false;
    if (products.value.length) parts.focus.openPlanSelect('product');
  }

  async function applyChange() {
    const change = pendingChange.value;
    if (!change || locked.value) return;
    session.openProductAfterClose = change.kind === 'task' && dialog.value === 'change';
    dialog.value = '';
    pendingChange.value = null;
    if (change.kind === 'task') {
      taskId.value = change.value;
      defaultFactory.value = '';
      productDrafts.value.clear();
      productRequests.value.clear();
      productSourceErrors.value.clear();
      parts.pieces.pieceChanges.value.clear();
      applyProductSelection([]);
      if (!session.openProductAfterClose && products.value.length) await parts.focus.openPlanSelect('product');
      return;
    }
    productId.value = change.value;
    rows.value = [];
    context.value = null;
    await loadSource(false);
  }

  function cancelChange() {
    dialog.value = '';
    pendingChange.value = null;
  }

  function requestChange(kind: ChangeKind, raw: unknown) {
    if (locked.value) return;
    const value = typeof raw === 'string' ? raw : '';
    const current = { task: taskId.value, product: productId.value };
    if (current[kind] === value) return;
    pendingChange.value = { kind, value };
    const draftEdited =
      kind === 'task' &&
      productPicker.value &&
      [...productDrafts.value.values()].some(draft => draft.rows.some(rowEdited));
    if (rows.value.some(rowEdited) || draftEdited) dialog.value = 'change';
    else applyChange();
  }

  return {
    applyProductSelection,
    selectProducts,
    onChangeDialogClosed,
    applyChange,
    cancelChange,
    requestChange
  };
}

export type PlanSelection = ReturnType<typeof usePlanSelection>;
