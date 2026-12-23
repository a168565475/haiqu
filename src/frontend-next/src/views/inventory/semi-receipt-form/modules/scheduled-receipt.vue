<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { AxiosError, isCancel } from 'axios';
import { fetchDirectReceiptOptions } from '@/api/internalReceipts';
import { fetchScheduleItems } from '@/api/productionScheduling';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { receiptPendingKey } from '@/utils/internalReceipt';
import type { ReceiptProduct } from '@/types/internalReceipt';
import PageState from '@/components/page/page-state.vue';
import ColorReceipt from './color-receipt.vue';

const props = defineProps<{ scheduleId: string; category: 'CUTTING' | 'SEWING'; warehouseDirect?: boolean }>();

const choices = ref<ReceiptProduct[]>([]);
const selected = ref('');
const loading = ref(false);
const error = ref('');
let pendingKey = '';
const owned = useIdentityOwnedStorage({ storage: 'session', key: uid => `${pendingKey}:user:${uid}` });

async function fetchProducts() {
  if (!props.warehouseDirect) {
    const { data } = await fetchScheduleItems({
      category: props.category,
      schedule_id: props.scheduleId,
      page_by: 'task'
    });
    return data;
  }
  const tasks = await fetchDirectReceiptOptions({ schedule_id: props.scheduleId });
  return tasks
    .flatMap(task => task.choices)
    .filter(choice => choice.plan_category === props.category && choice.schedule_id === props.scheduleId)
    .flatMap(choice => choice.products);
}

function receivable(row: ReceiptProduct) {
  const producing =
    props.warehouseDirect || ('production_task_status' in row && row.production_task_status === 'IN_PRODUCTION');
  return producing && (props.category !== 'SEWING' || row.planned_quantity > 0);
}

/** 有待核对的提交时按原产品核对；只有一款时直接带入，多款由员工按实物选 */
function defaultChoice(pending: string[]) {
  if (pending.length) return pending[0]!;
  return choices.value.length === 1 ? choices.value[0]!.id : '';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const products = await fetchProducts();
    owned.assertCurrent();
    const pending: string[] = [];
    choices.value = products.filter(row => {
      if (row.schedule_id !== props.scheduleId) return false;
      pendingKey = receiptPendingKey(row.id, props.category, props.warehouseDirect);
      if (owned.read() === null) return receivable(row);
      pending.push(row.id);
      return true;
    });
    if (!choices.value.length) {
      error.value = props.warehouseDirect
        ? '没有可入库的款色，请返回车间入库核对。'
        : '没有可入库的款色，请返回作业计划核对。';
    }
    selected.value = defaultChoice(pending);
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return;
    error.value =
      (cause instanceof AxiosError && cause.response?.data?.error?.message) || '无法读取入库款色或待核对记录，请重试。';
  } finally {
    if (owned.isCurrent()) loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="error" error-title="无法办理入库" @retry="load">
    <!-- 选片、手改数量和预览版本按排产产品暂存，整批共用一次交仓日期 -->
    <ColorReceipt
      v-if="choices.length"
      :choices="choices"
      :source-id="selected"
      :category="category"
      :warehouse-direct="warehouseDirect"
    />
  </PageState>
</template>
