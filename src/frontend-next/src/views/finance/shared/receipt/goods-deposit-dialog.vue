<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { isCancel } from 'axios';
import { fetchFinanceAvailableDeposits } from '@/api/financeReceipts';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { ReceiptDepositOption, ReceiptFile, ReceiptStatementContext } from '@/types/financeReceipts';
import { moneyCents, moneyText, totalCents } from '../../goodsAmounts';
import { loadMessage } from '../request-error';

/** 选择本对账单的订金；只选单据，核销金额回到登记窗口填写 */
const props = defineProps<{
  modelValue: boolean;
  statement: ReceiptStatementContext;
  selected: ReceiptDepositOption[];
  selectionEtag: string;
  maximumAmount: string;
}>();
const emit = defineEmits<{
  'update:modelValue': [value: boolean];
  confirm: [value: ReceiptDepositOption[]];
  preview: [receiptId: string, file: ReceiptFile];
  stale: [];
}>();

const PAGE_SIZE = 20;
const rows = ref<ReceiptDepositOption[]>([]);
const draft = ref<ReceiptDepositOption[]>([]);
const q = ref('');
const page = ref(1);
const total = ref(0);
const loading = ref(false);
const error = ref('');
const stale = ref(false);
/** 已按当前账单版本核对过余额的订金 */
const verifiedIds = ref(new Set<string>());
let controller: AbortController | undefined;

function reason(row: ReceiptDepositOption) {
  if (!row.can_select || row.status !== 'ACTIVE') return row.blocked_reason || '该订金不可用';
  const amount = moneyCents(row.available_amount);
  return amount === null || amount <= 0n ? '该订金暂无可用余额' : '';
}
const isChosen = (row: ReceiptDepositOption) => draft.value.some(item => item.id === row.id);
const selectedTotal = computed(() => totalCents(draft.value.map(row => row.available_amount)));
const selectionError = computed(() => {
  if (draft.value.some(row => reason(row))) return '已选订金的状态已变化，请移除不可用订金后重新确认。';
  if (draft.value.some(row => !verifiedIds.value.has(row.id))) return '请查看已选订金所在页，核对最新余额后确认。';
  return '';
});
const blocked = computed(() => loading.value || Boolean(error.value) || stale.value);
const emptyText = computed(() => {
  if (error.value) return '加载失败，请重试';
  if (loading.value) return '正在加载订金…';
  return q.value ? '没有匹配的订金收款单' : '本对账单暂无订金';
});

function toggle(row: ReceiptDepositOption, selected: boolean) {
  if (blocked.value || (selected && reason(row))) return;
  const others = draft.value.filter(item => item.id !== row.id);
  draft.value = selected ? [...others, row] : others;
}

function cancel() {
  controller?.abort();
  controller = undefined;
}

async function load(nextPage = page.value) {
  page.value = nextPage;
  cancel();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  try {
    const query = { q: q.value.trim(), page: nextPage, page_size: PAGE_SIZE, include_unavailable: true };
    const result = await fetchFinanceAvailableDeposits(props.statement.id, query, request.signal);
    if (controller !== request) return;
    rows.value = result.data;
    total.value = result.meta.total;
    stale.value = result.statement_etag !== props.statement.etag;
    if (stale.value) {
      emit('stale');
      return;
    }
    result.data.forEach(row => verifiedIds.value.add(row.id));
    // 回填最新可用余额；登记窗口保留已填金额并重新校验，不悄悄减少核销额
    draft.value = draft.value.map(item => result.data.find(row => row.id === item.id) || item);
  } catch (cause) {
    if (controller === request && !isCancel(cause)) error.value = loadMessage(cause, '订金未能加载，请重试。');
  } finally {
    if (controller === request) loading.value = false;
  }
}

watch(
  () => [props.modelValue, props.statement.id, props.statement.etag] as const,
  ([open]) => {
    cancel();
    loading.value = false;
    if (!open) return;
    q.value = '';
    rows.value = [];
    draft.value = [...props.selected];
    stale.value = false;
    const verified = props.selectionEtag === props.statement.etag ? props.selected.map(row => row.id) : [];
    verifiedIds.value = new Set(verified);
    load(1);
  },
  { immediate: true }
);
onBeforeUnmount(cancel);

function confirm() {
  if (blocked.value || selectionError.value) return;
  emit('confirm', [...draft.value]);
  emit('update:modelValue', false);
}
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    title="选择订金"
    :width="1000"
    :min-width="280"
    :minimizable="false"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="flex-col gap-12px">
      <p class="text-secondary">
        仅 {{ statement.number }} 的订金；选入后填写本次核销金额，未用余额保留。本次最多可抵扣 {{ maximumAmount }} 元。
      </p>
      <form class="flex-y-center gap-12px" @submit.prevent="load(1)">
        <ListSearch
          v-model="q"
          class="w-224px!"
          label="搜索订金收款单号"
          placeholder="订金收款单号"
          @search="load(1)"
        />
        <ElButton type="primary" plain native-type="submit" :loading="loading">查询</ElButton>
        <ElButton :disabled="loading" @click="load()">刷新</ElButton>
      </form>
      <ElAlert
        v-if="stale"
        title="账单资金已有变化。请关闭选单，刷新账单余额并比较当前输入后重新选择。"
        type="warning"
        :closable="false"
      />
      <ElAlert
        v-if="error"
        :title="rows.length ? `${error} 当前仍显示上次结果，不能确认选择。` : error"
        type="error"
        :closable="false"
      />
      <ElTable v-loading="loading" :data="rows" row-key="id" max-height="400" :aria-busy="loading">
        <ElTableColumn label="选择" width="60" align="center">
          <template #default="{ row }">
            <ElCheckbox
              :model-value="isChosen(row)"
              :disabled="blocked || (!isChosen(row) && Boolean(reason(row)))"
              :aria-label="`选择订金${row.number}`"
              @change="toggle(row, Boolean($event))"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn prop="number" label="原订金收款单" min-width="156" />
        <ElTableColumn label="到账日期" width="112">
          <template #default="{ row }">{{ row.received_on || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn prop="deposit_amount" label="原收款（元）" min-width="116" align="right" />
        <ElTableColumn prop="available_amount" label="未用金额（元）" min-width="120" align="right" />
        <ElTableColumn label="状态 / 不可选原因" min-width="150">
          <template #default="{ row }">{{ reason(row) || '可选择' }}</template>
        </ElTableColumn>
        <ElTableColumn label="原水单" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <ElButton
              v-for="file in row.attachments"
              :key="file.file_id"
              link
              type="primary"
              :title="file.original_name"
              @click="emit('preview', row.id, file)"
            >
              {{ file.original_name }}
            </ElButton>
            <span v-if="!row.attachments.length" class="text-secondary">无水单记录</span>
          </template>
        </ElTableColumn>
        <template #empty>{{ emptyText }}</template>
      </ElTable>
      <p v-if="selectionError" class="text-danger" role="alert">{{ selectionError }}</p>
      <div class="flex-y-center justify-between">
        <span>
          已选 {{ draft.length }} 笔 · 可用余额
          <strong class="font-600 tabular-nums">{{ moneyText(selectedTotal) }}</strong>
          元
        </span>
        <ElPagination
          :current-page="page"
          :page-size="PAGE_SIZE"
          :total="total"
          layout="prev, pager, next"
          :disabled="loading"
          @current-change="load"
        />
      </div>
    </div>
    <template #footer>
      <ElButton @click="emit('update:modelValue', false)">取消</ElButton>
      <ElButton type="primary" :disabled="blocked || Boolean(selectionError)" @click="confirm">确认选择</ElButton>
    </template>
  </AppWindowDialog>
</template>
