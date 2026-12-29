import { ElMessage } from 'element-plus';
import { isAxiosError, isCancel } from 'axios';
import { createPrintOrder, fetchPrintOptions, findPrintOrder } from '@/api/cutPiecePrinting';
import { createTubeOrder, fetchTubeOptions, findTubeOrder } from '@/api/tubeOutsourcing';
import type { TubeOrderResult, TubePendingOrderInput } from '@/types/tubeOutsourcing';
import { errorText } from './plan-text';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';
import type { PlanPayload } from './use-plan-payload';
import type { PlanSelection } from './use-plan-selection';
import type { PlanSources } from './use-plan-sources';
import type { PlanValidation } from './use-plan-validation';

interface SaveParts {
  catalog: Catalog;
  lines: PlanLines;
  sources: PlanSources;
  selection: PlanSelection;
  validation: PlanValidation;
  payload: PlanPayload;
  onSaved: () => void;
  /** 旧请求已确认不存在后，重新按总单打开本页 */
  reopen: () => Promise<void>;
}

/** 没有单价或计价方式、或按部位绑定五金的请求，是委外总单上线前留下的格式 */
function isOldFormat(request: TubePendingOrderInput, cutting: boolean) {
  const priceMissing = request.lines.some(
    line => line.unit_price === undefined || (!cutting && line.price_unit === undefined)
  );
  return priceMissing || Boolean(request.materials?.some(line => 'component_identity' in line));
}

/**
 * 保存委外总单。请求编号和内容先写进浏览器再提交；结果不明时只按原编号查询，
 * 用户点“核对本次提交”才用原内容重试，不会生成第二张单。
 */
export function useSavePlan(state: FormState, parts: SaveParts) {
  const { entry, router, owned, session, options, context, rows, taskId, productId, productIds, productDrafts } = state;
  const { saving, error, dialog, pending, storageError, legacyRequest, warn, storageAvailable, clearPending } = state;
  const { task, product, products, craftId } = parts.catalog;
  const { loadPlanProduct, refreshPlanSources } = parts.sources;
  const { printEntry, sewingEntry, cutting, categoryName } = entry;

  function fetchOptions(forCreation: boolean) {
    return printEntry ? fetchPrintOptions(forCreation) : fetchTubeOptions(cutting ? 'cutting' : undefined, forCreation);
  }

  async function saved(result: TubeOrderResult) {
    owned.assertCurrent();
    if (!result.id || !result.order_number || result.client_request_id !== pending.value?.client_request_id) {
      throw new Error('保存结果不完整，请核对本次提交。');
    }
    const message = legacyRequest.value
      ? `已查到原${categoryName}外发单 ${result.order_number}。`
      : `已保存委外总单 ${result.order_number}，可分次登记实际外发。`;
    if (!clearPending()) return;
    state.savedOrder.value = result.order_number;
    dialog.value = '';
    parts.lines.clearRows();
    parts.onSaved();
    ElMessage.success({ message, duration: 6000 });
    owned.assertCurrent();
    await router.push({
      name: printEntry ? 'cut-piece-printing-detail' : 'workshop-outsourcing-tube-detail',
      params: { id: result.id }
    });
    owned.assertCurrent();
  }

  /** 服务端明确未受理后，放开表单让用户改 */
  async function resumeEditing(freshRequest: boolean) {
    if (freshRequest) return clearPending();
    // 回读原请求时使用完整清单，重新开放编辑前切回建单范围。
    try {
      const available = await fetchOptions(true);
      if (!clearPending()) return false;
      options.value = available;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      error.value = errorText(cause, '可建单产品加载失败，原请求已保留，请稍后重新核对。');
      return false;
    }
    if (!task.value) taskId.value = '';
    if (productIds.value.length) {
      const availableIds = productIds.value.filter(id => products.value.some(option => option.id === id));
      if (availableIds.length !== productIds.value.length) parts.selection.applyProductSelection(availableIds);
    } else if (!product.value) {
      productId.value = '';
      context.value = null;
      rows.value = [];
    }
    return true;
  }

  function noteMissing() {
    error.value = '暂未查到这笔外发单，填写内容已保留。点右下角“核对本次提交”，系统会先查单，再按原编号重试。';
  }

  async function queryPending(onMissing: () => void | Promise<void>) {
    const request = pending.value;
    if (!request || !owned.isCurrent() || storageError.value) return;
    try {
      owned.assertCurrent();
      const result = await (printEntry ? findPrintOrder : findTubeOrder)(request.client_request_id);
      owned.assertCurrent();
      await saved(result);
      owned.assertCurrent();
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return;
      if (isAxiosError(cause) && cause.response?.status === 404) await onMissing();
      else error.value = '暂时无法查询这笔外发单的保存结果，填写内容已保留。稍后点右下角“核对本次提交”。';
    }
  }

  /** 同单里某一款已被别的总单占用：定位到那一款，重读它的 BOM */
  async function reviewConflict(cause: unknown, request: TubePendingOrderInput, freshRequest: boolean) {
    const meta = isAxiosError(cause) ? cause.response?.data?.error?.meta : undefined;
    const affected = products.value.find(option =>
      meta?.product_line_id
        ? option.id === meta.product_line_id
        : option.schedule_product_id === meta?.schedule_product_id
    );
    if (!(await resumeEditing(freshRequest))) return;
    dialog.value = '';
    if (affected) {
      const original = request.products?.find(group =>
        group.product_line_id
          ? group.product_line_id === affected.id
          : group.schedule_product_id === affected.schedule_product_id
      );
      await loadPlanProduct(affected.id, true, original?.lines);
      if (!owned.isCurrent()) return;
    }
    warn([affected?.label, errorText(cause, '请重新核对此产品后保存。')].filter(Boolean).join(' · '));
  }

  /** 服务端明确拒绝：保留填写内容；版本过期或工艺不符时顺带刷新 BOM */
  async function reviewRejection(cause: unknown, request: TubePendingOrderInput, freshRequest: boolean) {
    const status = isAxiosError(cause) ? cause.response?.status : undefined;
    const oldFormat = isOldFormat(request, cutting);
    if (!(await resumeEditing(freshRequest))) return;
    dialog.value = '';
    if (request.is_plan && !request.products && context.value && !productDrafts.value.has(productId.value)) {
      productDrafts.value.set(productId.value, { context: context.value, rows: rows.value });
    }
    const needsRefresh = status === 412 || status === 428 || (sewingEntry && request.craft_id !== craftId.value);
    let message = errorText(cause, '未能保存，请检查填写内容。');
    if (status === 400 && oldFormat) message += ' 这是旧格式请求，请重新填写加工单价并核对加工厂后保存。';
    if (needsRefresh) {
      await refreshPlanSources();
      if (!owned.isCurrent()) return;
      message += context.value ? ' 已刷新额度，请重新核对后保存。' : ' 请刷新额度后重新核对。';
    }
    if (status === 403 || status === 404) error.value = message;
    warn(message);
  }

  async function reviewFailure(cause: unknown, request: TubePendingOrderInput, freshRequest: boolean) {
    const response = isAxiosError(cause) ? cause.response : undefined;
    const status = response?.status;
    if (!freshRequest && (status === 403 || status === 404)) {
      error.value = `${errorText(cause, '当前无法保存。')} 原提交结果仍需核对，已保留原请求编号及内容。`;
      warn(error.value);
      return;
    }
    if (status === 409 && request.products && response?.data?.error?.code === 'SEWING_GROUP_PRODUCT_CONFLICT') {
      await reviewConflict(cause, request, freshRequest);
      return;
    }
    if (status && [400, 403, 404, 412, 428].includes(status)) {
      await reviewRejection(cause, request, freshRequest);
      return;
    }
    // 超时不能视为失败：仅同一身份继续按原编号查询。
    owned.assertCurrent();
    await queryPending(noteMissing);
  }

  async function postPending(freshRequest = false) {
    const request = pending.value;
    if (!request || legacyRequest.value || storageError.value || !storageAvailable()) return;
    try {
      owned.assertCurrent();
      const result = await (printEntry ? createPrintOrder : createTubeOrder)(request);
      owned.assertCurrent();
      await saved(result);
      owned.assertCurrent();
    } catch (cause) {
      // 旧POST的catch绝不能在新身份下启动原UUID查询或重放。
      if (isCancel(cause) || !owned.isCurrent()) return;
      await reviewFailure(cause, request, freshRequest);
    }
  }

  async function recoverPending(allowRetry: boolean) {
    await queryPending(async () => {
      if (legacyRequest.value) {
        if (!clearPending()) return;
        warn(`未查到旧${categoryName}外发单，已清除本次待核对记录。请按委外总单重新填写。`);
        await parts.reopen();
      } else if (allowRetry) {
        owned.assertCurrent();
        await postPending();
      } else noteMissing();
    });
  }

  /** 查询或提交期间锁住整页 */
  async function whileSaving(action: () => Promise<void>) {
    saving.value = true;
    try {
      await action();
    } finally {
      if (owned.isCurrent()) saving.value = false;
    }
  }

  function otherPageHasPending() {
    try {
      if (owned.read() === null) return false;
      warn('另一个页面有待核对的提交，请刷新本页核对后再新建。');
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return true;
      storageError.value = true;
      warn('浏览器无法读取待核对请求，本次尚未提交。请允许本站本地存储后重试。');
    }
    return true;
  }

  function rememberRequest(payload: TubePendingOrderInput) {
    try {
      const raw = JSON.stringify(payload);
      owned.write(raw);
      session.pendingRaw = raw;
      return true;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageError.value = true;
      warn('浏览器无法保存请求编号，本次尚未提交。请允许本站本地存储后重试。');
      return false;
    }
  }

  async function save() {
    if (!owned.isCurrent() || saving.value || storageError.value || !storageAvailable()) return;
    if (pending.value) {
      error.value = '';
      await whileSaving(() => recoverPending(true));
      return;
    }
    const sourceProductId = printEntry ? product.value?.id : product.value?.schedule_product_id;
    if (!parts.validation.validate() || !context.value || !sourceProductId || otherPageHasPending()) return;
    const payload = parts.payload.buildPayload();
    if (!rememberRequest(payload)) return;
    pending.value = payload;
    error.value = '';
    await whileSaving(() => postPending(true));
  }

  const submit = () => (pending.value ? save() : parts.validation.checkDispatch());

  return { fetchOptions, recoverPending, whileSaving, save, submit };
}

export type SavePlan = ReturnType<typeof useSavePlan>;
