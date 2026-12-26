import { ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { createDelivery, createMaterialReceiving, createSampleMaterialReceiving } from '@/api/inventory';
import { createClientUuid } from '@/utils/clientUuid';
import type { DeliveryReceivingResult, SampleMaterialReceivingPayload } from '@/types/inventory';
import { expectedRemaining, isWeightPipe, receivedRoots, receivingAmount } from './receiving-line';
import type { ReceivingMode, ReceivingRow } from './receiving-line';
import { receiptResponseUncertain, receivingErrorMessage } from './request-error';

interface SubmitContext {
  mode: Readonly<Ref<ReceivingMode>>;
  rows: Ref<ReceivingRow[]>;
  selectedRows: Readonly<Ref<ReceivingRow[]>>;
  form: { inboundDate: string; remark: string };
  sourceId: Readonly<Ref<string>>;
  materialSection: Readonly<Ref<string | undefined>>;
  /** 读取明细时的版本，提交时作为 If-Match */
  receivingVersion: Readonly<Ref<string>>;
  submitting: Ref<boolean>;
  assertCurrent: () => void;
  isCurrent: () => boolean;
  /** 重新读取下方入库记录 */
  refreshHistory: () => void;
}

const notReadyMessages: Record<ReceivingMode, string> = {
  DIRECT: '请核对送货供应商、到货日期、数量和库区，每次最多提交 100 项。',
  SAMPLE: '请核对入库日期和全部明细的库区；每批最多提交 100 项。',
  ORDER: '请核对到货日期、数量和库区；每批最多提交 100 项。'
};

/** 三种收货的提交。内容不变时重试沿用同一个请求标识，后端据此不会重复入库 */
export function useReceivingSubmit(context: SubmitContext) {
  const { mode, rows, selectedRows, form, sourceId, materialSection, receivingVersion } = context;
  const receiptCreated = ref(false);
  /** 一车货提交后各类材料生成的入库单，用来给一句汇总 */
  const deliveryResult = ref<DeliveryReceivingResult>();
  let sampleAttempt: { fingerprint: string; payload: SampleMaterialReceivingPayload } | null = null;
  let receiptAttempt: { fingerprint: string; requestId: string } | null = null;

  async function submitBatch<Content extends object>(
    content: Content,
    send: (payload: Content & { client_request_id: string }) => Promise<unknown>
  ) {
    const fingerprint = JSON.stringify(content);
    if (receiptAttempt?.fingerprint !== fingerprint) {
      receiptAttempt = { fingerprint, requestId: createClientUuid() };
    }
    const payload = { ...content, client_request_id: receiptAttempt.requestId };
    try {
      await send(payload);
    } catch (error) {
      if (!receiptResponseUncertain(error)) throw error;
      context.assertCurrent();
      await send(payload);
    }
  }

  function submitDirect() {
    const version = receivingVersion.value;
    const content = {
      production_task_id: sourceId.value,
      inbound_date: form.inboundDate,
      remark: form.remark,
      items: selectedRows.value.map(row => ({
        line_key: row.line.id,
        supplier_id: row.supplierId,
        zone_id: row.zoneId,
        remark: row.remark,
        ...receivingAmount(row, 'DIRECT')
      }))
    };
    return submitBatch(content, async payload => {
      deliveryResult.value = await createDelivery(payload, version);
    });
  }

  function submitSample() {
    const content = {
      purchase_order_id: sourceId.value,
      inbound_date: form.inboundDate,
      remark: form.remark,
      items: rows.value.map(row => {
        const { line } = row;
        const item = { purchase_order_line_id: line.id, zone_id: row.zoneId, remark: row.remark };
        if (!isWeightPipe(line)) return item;
        const weight = line.remaining_weight_kg ?? line.remaining_quantity;
        return { ...item, received_weight_kg: weight, received_bar_count: receivedRoots(row, 'SAMPLE') };
      })
    };
    const fingerprint = JSON.stringify(content);
    if (sampleAttempt?.fingerprint !== fingerprint) {
      sampleAttempt = { fingerprint, payload: { ...content, client_request_id: createClientUuid() } };
    }
    return createSampleMaterialReceiving(sampleAttempt.payload, receivingVersion.value);
  }

  function submitOrder() {
    const content = {
      inbound_date: form.inboundDate,
      remark: form.remark,
      ...(materialSection.value ? { material_section: materialSection.value } : {}),
      items: selectedRows.value.map(row => ({
        purchase_order_line_id: row.line.id,
        zone_id: row.zoneId,
        remark: row.remark,
        ...receivingAmount(row, 'ORDER'),
        expected_remaining_quantity: expectedRemaining(row.line)
      }))
    };
    return submitBatch(content, createMaterialReceiving);
  }

  function reportFailure(error: unknown) {
    const direct = mode.value === 'DIRECT';
    if (mode.value !== 'SAMPLE' && receiptResponseUncertain(error)) {
      context.refreshHistory();
      const place = direct ? '请刷新核对本任务的入库记录' : '请先核对这张采购单的收货明细';
      ElMessage.warning(`暂未收到收货结果，${place}。`);
      return;
    }
    const fallback =
      mode.value === 'SAMPLE' ? '全部入库失败，请核对收货明细后重试。' : '提交收货失败，请核对收货明细后重试。';
    ElMessage.error(receivingErrorMessage(error, fallback));
  }

  /** 返回 true 表示收货已登记，之后不能再提交同一批 */
  async function sendReceiving(): Promise<boolean> {
    const senders = { DIRECT: submitDirect, SAMPLE: submitSample, ORDER: submitOrder };
    const submittedSourceId = sourceId.value;
    context.submitting.value = true;
    try {
      context.assertCurrent();
      await senders[mode.value]();
      context.assertCurrent();
      if (sourceId.value !== submittedSourceId) return false;
      receiptCreated.value = true;
      context.refreshHistory();
      return true;
    } catch (error) {
      if (isCancel(error) || !context.isCurrent()) return false;
      reportFailure(error);
      context.submitting.value = false;
      return false;
    }
  }

  const warnNotReady = () => ElMessage.warning(notReadyMessages[mode.value]);

  return { receiptCreated, deliveryResult, sendReceiving, warnNotReady };
}
