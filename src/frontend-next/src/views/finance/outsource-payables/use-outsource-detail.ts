import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  confirmOutsourcePayable,
  fetchOutsourcePayable,
  fetchPayableFactories,
  priceOutsourcePayable,
  reviewOutsourcePayableManualLines
} from '@/api/financeOutsourcePayables';
import { compactDecimal } from '@/utils/compactDecimal';
import { isPositivePieceCount } from '@/utils/outsourcingQuantities';
import { useAuthStore } from '@/stores/auth';
import type {
  ManualPayableReview,
  OutsourcePayableDetail,
  OutsourcePayablePricing,
  PayableFactoryOption
} from '@/types/financeOutsourcePayables';
import { httpStatus, loadMessage, serverFieldErrors } from '../shared/request-error';
import { hasAmount } from './outsource-labels';

export type DetailAction = 'price' | 'priceAndConfirm' | 'confirm' | 'manual';

function errorText(cause: unknown, fallback: string) {
  const fields = Object.values(serverFieldErrors(cause))
    .flat()
    .filter(value => typeof value === 'string');
  return fields.join('；') || loadMessage(cause, fallback);
}

/** 表单里各项的起始值；与它不同才算改过 */
const initialForm = (row?: OutsourcePayableDetail) => ({
  price: compactDecimal(row?.unit_price ?? row?.reference_unit_price, ''),
  area: compactDecimal(row?.unit_area_sqm, ''),
  factory: row?.factory_id || '',
  reference: row?.coverage_reference ?? '',
  coveredQty: row?.coverage_reference ? compactDecimal(row.coverage_quantity, '') : '',
  coveredAmount: row?.coverage_reference ? compactDecimal(row.coverage_amount, '') : ''
});

/** 外发应付明细：核价、旧账凭证、手录核对和财务确认，都带着读取时的版本提交 */
export function useOutsourceDetail(id: string, updated: () => void) {
  const auth = useAuthStore();
  const has = (code: string) => auth.user?.is_superuser === true || auth.hasPermission(code);
  const detail = ref<OutsourcePayableDetail>();
  const loading = ref(false);
  const saving = ref(false);
  /** 版本已经过期：只能重新读取，不能再提交 */
  const stale = ref(false);
  const error = ref('');
  const factories = ref<PayableFactoryOption[]>([]);
  const factoryError = ref('');
  const loadingFactories = ref(false);
  const coverage = ref(false);
  const reviews = ref<ManualPayableReview[]>([]);
  const reviewsReady = ref(true);
  const form = reactive(initialForm());
  let active = true;
  let factoryRequest = 0;

  const canChange = has('finance.change_outsourcepayable');
  const canConfirm = has('finance.confirm_outsourcepayable');
  const editing = computed(
    () => canChange && ['WAITING_PRICE', 'WAITING_FINANCE_CONFIRM'].includes(detail.value?.status ?? '')
  );
  const mayConfirm = computed(() => canConfirm && detail.value?.status === 'WAITING_FINANCE_CONFIRM');
  const canReviewConfirmed = computed(
    () =>
      canChange &&
      detail.value?.status === 'WAITING_PAYMENT' &&
      detail.value.manual_candidates.some(row => row.editable)
  );
  const unresolved = computed(() => Boolean(detail.value?.manual_candidates.some(row => !row.decision)));
  /** 差额单沿用原单的加工厂和面积 */
  const isFirst = computed(() => Boolean(detail.value) && !hasAmount(detail.value?.prior_quantity));
  const mayEditFactory = computed(() => isFirst.value && !detail.value?.source_snapshot.billing_factory_id);
  const byArea = computed(() => detail.value?.price_unit === 'SQUARE_METER');
  const mayEditArea = computed(
    () => byArea.value && isFirst.value && !detail.value?.source_snapshot.billing_unit_area_sqm
  );

  const hasEdits = computed(() => {
    const row = detail.value;
    if (!row) return false;
    const initial = initialForm(row);
    const changed = (keys: Array<keyof typeof initial>) => keys.some(key => form[key] !== initial[key]);
    if (reviews.value.length || changed(['price', 'area', 'factory'])) return true;
    if (coverage.value !== Boolean(row.coverage_reference)) return true;
    return coverage.value && changed(['reference', 'coveredQty', 'coveredAmount']);
  });
  const coverageReady = computed(
    () =>
      !coverage.value ||
      Boolean(form.reference.trim() && isPositivePieceCount(form.coveredQty) && form.coveredAmount.trim())
  );
  const canSave = computed(
    () =>
      reviewsReady.value &&
      Boolean(form.price.trim() && form.factory) &&
      (!byArea.value || Boolean(form.area.trim())) &&
      coverageReady.value
  );

  function show(row: OutsourcePayableDetail) {
    detail.value = row;
    Object.assign(form, initialForm(row));
    factories.value = row.factory_id ? [{ id: row.factory_id, name: row.factory_name }] : [];
    coverage.value = Boolean(row.coverage_reference);
  }

  async function load() {
    loading.value = true;
    error.value = '';
    stale.value = false;
    try {
      const row = await fetchOutsourcePayable(id);
      if (active) show(row);
    } catch (cause) {
      if (!active) return;
      detail.value = undefined;
      error.value = errorText(cause, '外发应付明细加载失败，请重新读取。');
    } finally {
      if (active) loading.value = false;
    }
  }

  async function loadFactories(query: string) {
    if (!detail.value) return;
    factoryRequest += 1;
    const request = factoryRequest;
    const latest = () => active && request === factoryRequest;
    loadingFactories.value = true;
    factoryError.value = '';
    try {
      const result = await fetchPayableFactories(query, detail.value.source_snapshot.craft_id);
      if (latest()) factories.value = result;
    } catch (cause) {
      if (!latest()) return;
      factories.value = [];
      factoryError.value = errorText(cause, '加工厂加载失败，请重试。');
    } finally {
      if (latest()) loadingFactories.value = false;
    }
  }

  function changeReviews(value: ManualPayableReview[], ready: boolean) {
    reviews.value = value;
    reviewsReady.value = ready;
  }

  function pricingInput(row: OutsourcePayableDetail, confirm: boolean): OutsourcePayablePricing {
    const input: OutsourcePayablePricing = { unit_price: form.price.trim() };
    if (confirm) input.confirm = true;
    if (mayEditFactory.value && row.factory_id !== form.factory) input.factory_id = form.factory;
    if (mayEditArea.value && initialForm(row).area !== form.area.trim()) input.unit_area_sqm = form.area.trim();
    if (reviews.value.length) input.manual_reviews = reviews.value;
    if (coverage.value || row.coverage_reference) {
      input.coverage_reference = coverage.value ? form.reference.trim() : '';
      input.coverage_quantity = coverage.value ? form.coveredQty.trim() : '0';
      input.coverage_amount = coverage.value ? form.coveredAmount.trim() : '0';
    }
    return input;
  }

  const actionAllowed = (action: DetailAction) => {
    if (action === 'confirm') return mayConfirm.value && !hasEdits.value && !unresolved.value;
    if (action === 'manual') return canReviewConfirmed.value && reviews.value.length > 0 && reviewsReady.value;
    return editing.value && canSave.value;
  };

  const requests: Record<
    DetailAction,
    { done: string; send: (row: OutsourcePayableDetail) => Promise<OutsourcePayableDetail> }
  > = {
    price: { done: '核价已保存', send: row => priceOutsourcePayable(row.id, pricingInput(row, false), row.etag) },
    priceAndConfirm: {
      done: '核价已保存并确认应付',
      send: row => priceOutsourcePayable(row.id, pricingInput(row, true), row.etag)
    },
    manual: {
      done: '手录核对已保存',
      send: row => reviewOutsourcePayableManualLines(row.id, reviews.value, row.etag)
    },
    confirm: { done: '外发应付已确认', send: row => confirmOutsourcePayable(row.id, row.etag) }
  };

  async function askConfirm(row: OutsourcePayableDetail) {
    try {
      await ElMessageBox.confirm(
        `确认${row.factory_name}的加工费 ${row.amount} 元？归属月份为 ${row.business_month}。`,
        '财务确认应付',
        { type: 'warning', confirmButtonText: '确认应付', cancelButtonText: '取消' }
      );
      return active;
    } catch {
      return false;
    }
  }

  async function submit(action: DetailAction) {
    const row = detail.value;
    if (!row || saving.value || stale.value || loading.value || !actionAllowed(action)) return;
    saving.value = true;
    error.value = '';
    try {
      if (action === 'confirm' && !(await askConfirm(row))) return;
      const result = await requests[action].send(row);
      if (!active) return;
      show(result);
      ElMessage.success(requests[action].done);
      updated();
    } catch (cause) {
      if (!active) return;
      stale.value = httpStatus(cause) === 412;
      error.value = stale.value ? '原记录已经更新，请重新读取后核对。' : errorText(cause, '操作未完成，请重试。');
    } finally {
      if (active) saving.value = false;
    }
  }

  onMounted(load);
  onBeforeUnmount(() => {
    active = false;
  });

  return {
    has,
    canConfirm,
    detail,
    loading,
    saving,
    stale,
    error,
    factories,
    factoryError,
    loadingFactories,
    coverage,
    reviews,
    reviewsReady,
    form,
    editing,
    mayConfirm,
    canReviewConfirmed,
    unresolved,
    byArea,
    mayEditFactory,
    mayEditArea,
    hasEdits,
    canSave,
    load,
    loadFactories,
    changeReviews,
    submit
  };
}

export type OutsourceDetailState = ReturnType<typeof useOutsourceDetail>;
