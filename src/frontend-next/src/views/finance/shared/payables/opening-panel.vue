<script setup lang="ts">
import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import {
  listOpeningPayables,
  listPayableAdjustments,
  voidOpeningPayable,
  voidPayableAdjustment
} from '@/api/financeOpeningAdjustments';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import { useAuthStore } from '@/stores/auth';
import type { OpeningPayable, PayableAdjustment } from '@/types/financeOpeningAdjustments';
import { ledgerMoney } from '../../supplierLedgerDisplay';
import PanelTable from '../panel-table.vue';
import { loadMessage } from '../request-error';
import { usePanelList } from '../use-panel-list';
import { askVoidReason } from './ask-void-reason';

type OpeningKind = 'opening' | 'adjustment';

/** 期初欠款、预付，以及月结调账、扣款；录错的可以作废 */
const props = defineProps<{ partyType: 'SUPPLIER' | 'FACTORY'; query: string; subTab: OpeningKind }>();
const emit = defineEmits<{ clearSearch: [] }>();

const auth = useAuthStore();
const canVoid = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('finance.confirm_purchasepayable')
);
const statusTags: Record<string, { label: string; tone: StatusTone }> = {
  WAITING_PAYMENT: { label: '待付款', tone: 'waiting' },
  PARTIALLY_PAID: { label: '部分已付', tone: 'active' },
  PAID: { label: '已结清', tone: 'done' },
  PREPAYMENT: { label: '期初预付', tone: 'active' },
  VOID: { label: '已作废', tone: 'neutral' }
};
const recordTag = (row: { status: string; status_display: string }) => ({
  label: row.status_display,
  tone: row.status === 'VOID' ? ('neutral' as const) : ('done' as const)
});

const { rows, total, page, pageSize, loading, error, reload, changePage } = usePanelList<
  OpeningPayable | PayableAdjustment
>({
  watch: () => [props.query, props.subTab, props.partyType],
  fetch: (nextPage, signal) => {
    const params = { page: nextPage, q: props.query || undefined, party_type: props.partyType };
    return props.subTab === 'opening' ? listOpeningPayables(params, signal) : listPayableAdjustments(params, signal);
  },
  errorText: '加载失败，请重试。'
});
const label = computed(() => (props.subTab === 'opening' ? '期初记录' : '调账单'));
const emptyText = computed(() => {
  if (props.subTab === 'opening') return props.query ? '没有匹配的期初记录' : '暂未切入期初余额记录';
  return props.query ? '没有匹配的调账 / 扣款记录' : '暂无调账 / 扣款记录';
});

async function handleVoid(row: OpeningPayable | PayableAdjustment) {
  const name = label.value;
  const submit = props.subTab === 'opening' ? voidOpeningPayable : voidPayableAdjustment;
  const reason = await askVoidReason(`作废${name} ${row.number}`);
  if (!reason) return;
  try {
    await submit(row.id, reason, row.etag);
    ElMessage.success(`${name}已作废。`);
    await reload();
  } catch (cause) {
    ElMessage.error(loadMessage(cause, '作废失败。'));
  }
}

defineExpose({ reload });
</script>

<template>
  <PanelTable
    :key="subTab"
    :rows="rows"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    :error-title="`${label}加载失败`"
    @retry="reload"
    @update:page="changePage"
  >
    <template v-if="subTab === 'opening'">
      <ElTableColumn prop="number" label="单号" width="155" fixed="left" />
      <ElTableColumn prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
      <ElTableColumn prop="direction_display" label="方向" width="100" />
      <ElTableColumn prop="cut_off_date" label="切账日" width="112" />
      <ElTableColumn label="期初金额（元）" width="132" align="right">
        <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="已付/已抵" width="120" align="right">
        <template #default="{ row }">{{ ledgerMoney(row.paid_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="剩余未付" width="120" align="right">
        <template #default="{ row }">{{ ledgerMoney(row.remaining_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="100">
        <template #default="{ row }">
          <StatusTag v-bind="statusTags[row.payment_status] ?? recordTag(row)" />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="source_code" label="原表号" width="85" />
      <ElTableColumn prop="note" label="备注" min-width="160" show-overflow-tooltip />
    </template>
    <template v-else>
      <ElTableColumn prop="number" label="调账单号" width="155" fixed="left" />
      <ElTableColumn prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
      <ElTableColumn prop="business_date" label="业务日期" width="112" />
      <ElTableColumn prop="reason_kind_display" label="类型" width="120" />
      <ElTableColumn label="金额（元）" width="130" align="right">
        <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="reason" label="原因说明" min-width="200" show-overflow-tooltip />
      <ElTableColumn label="状态" width="92">
        <template #default="{ row }"><StatusTag v-bind="recordTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn prop="recorded_by_name" label="经办人" width="100" show-overflow-tooltip />
    </template>
    <ElTableColumn v-if="canVoid" label="操作" width="86" fixed="right">
      <template #default="{ row }">
        <ElButton v-if="row.status === 'ACTIVE'" size="small" type="danger" plain @click="handleVoid(row)">
          作废
        </ElButton>
      </template>
    </ElTableColumn>
    <template #empty>
      <strong class="text-ink font-600">{{ emptyText }}</strong>
      <ElButton v-if="query" @click="emit('clearSearch')">清除筛选</ElButton>
    </template>
  </PanelTable>
</template>
