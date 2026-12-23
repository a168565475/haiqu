import { isCancel } from 'axios';
import { fetchPrintSource } from '@/api/cutPiecePrinting';
import { fetchTubeSource } from '@/api/tubeOutsourcing';
import type { TubePendingOrderInput } from '@/types/tubeOutsourcing';
import { cutPieceSourceError, errorText } from './plan-text';
import type { PlanProduct } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';

/** 读取各产品的 BOM 计划来源；每款只认最后一次请求的结果 */
export function usePlanSources(state: FormState, catalog: Catalog, lines: PlanLines) {
  const { entry, owned, session, context, rows, source, pending, error, productId } = state;
  const { productDrafts, productRequests, productSourceErrors, singleSourceLoading } = state;
  const { product, products, productPicker, selectedProductIds, craftId } = catalog;
  const { printEntry, cutting, categoryName } = entry;

  function displayProduct() {
    const draft = productDrafts.value.get(productId.value);
    context.value = draft?.context ?? null;
    rows.value = draft?.rows ?? [];
    if (draft) source.value = draft.context.source_kind;
  }

  function fetchPlanProduct(option: PlanProduct) {
    if (printEntry) return fetchPrintSource(option.id, craftId.value);
    return fetchTubeSource({
      schedule_product_id: option.schedule_product_id!,
      category: cutting ? 'cutting' : 'tube',
      ...(cutting ? { craft_id: craftId.value } : {}),
      is_plan: true
    });
  }

  /** 待核对请求里这款产品原来提交的行 */
  function submittedLines(option: PlanProduct) {
    return pending.value?.products?.find(group =>
      group.product_line_id
        ? group.product_line_id === option.id
        : group.schedule_product_id === option.schedule_product_id
    )?.lines;
  }

  async function loadPlanProduct(id: string, preserve = true, savedLines?: TubePendingOrderInput['lines']) {
    const option = products.value.find(item => item.id === id);
    if (!option || !owned.isCurrent()) return;
    if ((!printEntry && !option.schedule_product_id) || (cutting && !craftId.value)) return;
    const request = Symbol(id);
    productRequests.value.set(id, request);
    const current = () => !session.disposed && owned.isCurrent() && productRequests.value.get(id) === request;
    const stored = savedLines ?? submittedLines(option);
    try {
      const result = await fetchPlanProduct(option);
      if (!current()) return;
      const oldRows = preserve ? productDrafts.value.get(id)?.rows || [] : [];
      productDrafts.value.set(id, { context: result, rows: lines.planRows(result, oldRows, stored) });
      productSourceErrors.value.delete(id);
      if (id === productId.value) displayProduct();
    } catch (cause) {
      if (isCancel(cause) || !current()) return;
      const issue = cutting
        ? cutPieceSourceError(cause)
        : { message: errorText(cause, '管材及额度加载失败，请重新加载。'), retryable: true };
      productSourceErrors.value.set(id, issue);
    } finally {
      if (current()) productRequests.value.delete(id);
    }
  }

  function fetchSingleSource(sourceProductId: string) {
    if (printEntry) return fetchPrintSource(sourceProductId, craftId.value);
    return fetchTubeSource({
      schedule_product_id: sourceProductId,
      is_plan: true,
      ...(cutting ? { source_kind: source.value, craft_id: craftId.value } : { category: 'tube' as const })
    });
  }

  /** 单产品待核对请求按委外总单的需求计划读取 BOM，不选择来源库区 */
  async function loadSingleSource(preserve: boolean) {
    session.sourceRequest += 1;
    const request = session.sourceRequest;
    const current = () => request === session.sourceRequest && !session.disposed && owned.isCurrent();
    productSourceErrors.value.clear();
    const sourceProductId = printEntry ? product.value?.id : product.value?.schedule_product_id;
    if (!sourceProductId || (cutting && !craftId.value)) {
      context.value = null;
      rows.value = [];
      singleSourceLoading.value = false;
      return;
    }
    singleSourceLoading.value = true;
    error.value = '';
    const previousRows = preserve ? rows.value : [];
    try {
      owned.assertCurrent();
      const result = await fetchSingleSource(sourceProductId);
      owned.assertCurrent();
      if (!current()) return;
      context.value = result;
      if (!cutting) source.value = result.source_kind;
      rows.value = lines.planRows(result, previousRows, pending.value?.lines);
    } catch (cause) {
      if (isCancel(cause) || !current()) return;
      const issue = cutting ? cutPieceSourceError(cause) : null;
      if (!preserve || !issue?.retryable) context.value = null;
      if (issue) productSourceErrors.value.set(productId.value, issue);
      else error.value = errorText(cause, `${categoryName}及额度加载失败，请重新加载。`);
    } finally {
      if (current()) singleSourceLoading.value = false;
    }
  }

  async function loadSource(preserve = true) {
    if (!owned.isCurrent()) return;
    if (!productPicker.value) await loadSingleSource(preserve);
    else if (productId.value && (!cutting || craftId.value)) await loadPlanProduct(productId.value, preserve);
    else displayProduct();
  }

  /** 有读取失败的产品时只重读失败的，其余已填内容不动 */
  async function refreshPlanSources() {
    if (!productPicker.value) {
      await loadSource(true);
      return;
    }
    const failed = selectedProductIds.value.filter(id => productSourceErrors.value.has(id));
    await Promise.all((failed.length ? failed : selectedProductIds.value).map(id => loadPlanProduct(id)));
  }

  const retryProduct = (id: string) => (productPicker.value ? loadPlanProduct(id) : loadSource());

  return { displayProduct, loadPlanProduct, loadSource, refreshPlanSources, retryProduct };
}

export type PlanSources = ReturnType<typeof usePlanSources>;
