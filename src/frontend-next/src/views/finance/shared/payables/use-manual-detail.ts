import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { confirmManualPayable, getManualPayable, priceManualPayable } from '@/api/financeManualPayables';
import type { ManualPayable, ManualPricingLine } from '@/types/financeManualPayables';
import { manualError } from './manual-error';

/** 手录应付详情：待确认时可以核价，核价保存后才能确认 */
export function useManualDetail(id: () => string, changed: () => void) {
  const detail = ref<ManualPayable>();
  const priceLines = ref<ManualPricingLine[]>([]);
  const priceDirty = ref(false);
  const etag = ref('');
  const loadingDetail = ref(false);
  const saving = ref(false);
  const error = ref('');
  let controller: AbortController | undefined;
  const draft = computed(() => detail.value?.status === 'DRAFT');

  function applyDocument(response: Awaited<ReturnType<typeof getManualPayable>>) {
    detail.value = response.record;
    etag.value = response.etag;
    priceDirty.value = false;
    priceLines.value = response.record.lines.map(line => ({
      id: line.id,
      unit_price: line.unit_price,
      amount: line.amount
    }));
  }

  async function reload() {
    controller?.abort();
    controller = undefined;
    detail.value = undefined;
    priceLines.value = [];
    priceDirty.value = false;
    error.value = '';
    loadingDetail.value = false;
    if (!id()) return;
    const request = new AbortController();
    controller = request;
    loadingDetail.value = true;
    try {
      const response = await getManualPayable(id(), request.signal);
      if (controller === request) applyDocument(response);
    } catch (cause) {
      if (controller === request && !isCancel(cause)) error.value = manualError(cause, '应付详情加载失败');
    } finally {
      if (controller === request) loadingDetail.value = false;
    }
  }

  const pricingInput = () =>
    priceLines.value.map(line => ({ ...line, unit_price: line.unit_price || null, amount: line.amount || null }));

  async function update(action: 'pricing' | 'confirm') {
    const current = detail.value;
    if (!current || saving.value) return;
    saving.value = true;
    error.value = '';
    try {
      const response =
        action === 'confirm'
          ? await confirmManualPayable(current.id, etag.value)
          : await priceManualPayable(current.id, pricingInput(), etag.value);
      applyDocument(response);
      ElMessage.success(action === 'confirm' ? '已确认应付' : '已保存核价');
      changed();
    } catch (cause) {
      error.value = manualError(cause, '操作失败，请重新读取详情。');
    } finally {
      saving.value = false;
    }
  }

  /** 改了单价后金额由服务器重算，原金额不再有效 */
  function priceChanged(index: number) {
    priceDirty.value = true;
    priceLines.value[index].amount = null;
  }

  watch(id, reload, { immediate: true });
  onBeforeUnmount(() => {
    controller?.abort();
    controller = undefined;
  });

  return { detail, priceLines, priceDirty, loadingDetail, saving, error, draft, reload, update, priceChanged };
}
