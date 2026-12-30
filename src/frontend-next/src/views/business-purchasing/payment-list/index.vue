<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Refresh } from '@element-plus/icons-vue';
import { actOnPayment, fetchBizPayments } from '@/api/businessPurchasing';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate } from '@/utils/format';
import type { Payment, PaymentAction } from '@/types/businessPurchasing';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { bizError, isStale } from '../shared/biz-access';
import FilePicker from '../shared/file-picker.vue';
import { paymentTone, yuan } from '../shared/payment-status';
import PayDialog from './modules/pay-dialog.vue';

type Tab = 'PENDING' | 'APPROVED' | 'PAID' | 'CLOSED';
const counts = ref({ PENDING: 0, APPROVED: 0 });
const list = useListPage<Payment, { status: Tab; q: string }>({
  filters: () => ({ status: 'PENDING', q: '' }),
  ordering: '',
  fetch: async state => {
    const page = await fetchBizPayments({
      page: state.page,
      page_size: state.pageSize,
      status: state.filters.status,
      q: state.filters.q || undefined
    });
    counts.value = page.counts;
    return page;
  },
  errorMessage: error => bizError(error, '付款加载失败，请稍后重试。'),
  refreshOnReturn: true
});
const { rows, total, loading, error: listError, draft, state } = list;
const TABS = computed<{ value: Tab; label: string }[]>(() => [
  { value: 'PENDING', label: `等审批 ${counts.value.PENDING}` },
  { value: 'APPROVED', label: `等付款 ${counts.value.APPROVED}` },
  { value: 'PAID', label: '已付款' },
  { value: 'CLOSED', label: '退回和撤回' }
]);
const status = computed(() => state.filters.status);
const EMPTY: Record<Tab, string> = {
  PENDING: '没有等审批的',
  APPROVED: '没有等付款的',
  PAID: '还没有付过款',
  CLOSED: '没有退回或撤回的'
};
const source = (row: Payment) =>
  row.order_id
    ? { name: 'biz-order-detail', params: { orderId: row.order_id } }
    : { name: 'biz-samples', query: { sample: row.sample_id } };

const payDialog = useTemplateRef<InstanceType<typeof PayDialog>>('payDialog');
const busy = ref('');
async function act(row: Payment, action: PaymentAction, body = {}) {
  if (busy.value) return;
  busy.value = row.id + action;
  try {
    const saved = await actOnPayment(row, action, body);
    ElMessage.success(`${saved.kind_label} ${yuan(saved.amount)}，${saved.status_label}。`);
  } catch (error) {
    ElMessage.error(
      isStale(error) ? '别人刚处理过这笔，已经刷新，请看过再操作。' : bizError(error, '操作失败，请重试。')
    );
  } finally {
    busy.value = '';
    list.load();
  }
}
async function reject(row: Payment) {
  const answer = await ElMessageBox.prompt('退回的原因', `退回 ${row.source_no} 的${row.kind_label}`, {
    inputValidator: value => Boolean(value?.trim()) || '请填写原因。',
    confirmButtonText: '退回',
    cancelButtonText: '取消'
  }).catch(() => null);
  if (answer) await act(row, 'reject', { reason: (answer as { value: string }).value });
}
async function undo(row: Payment) {
  const agreed = await ElMessageBox.confirm('这笔会回到“等付款”，可以重新登记。', '付款登记错了？', {
    confirmButtonText: '作废这次登记',
    cancelButtonText: '取消'
  }).catch(() => false);
  if (agreed) await act(row, 'undo');
}

onMounted(list.load);
</script>

<template>
  <ListPage title="付款">
    <template #actions>
      <ListSearch
        v-model="draft.q"
        class="w-240px! flex-none!"
        label="搜索付款"
        placeholder="单号、供应商"
        @search="list.search"
      />
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
    </template>
    <ElTabs v-model="draft.status" class="payment-tabs" @tab-change="list.search">
      <ElTabPane v-for="tab in TABS" :key="tab.value" :label="tab.label" :name="tab.value" />
    </ElTabs>
    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="listError"
      error-title="付款加载失败"
      class="is-two-line"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="单号" min-width="130" fixed="left">
        <template #default="{ row }"><CellLink :to="source(row as Payment)" :text="row.source_no" /></template>
      </ElTableColumn>
      <ElTableColumn label="申请什么" prop="kind_label" width="90" />
      <ElTableColumn label="金额" width="120" align="right">
        <template #default="{ row }">
          <strong class="font-600">{{ yuan(row.amount) }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="付给谁" min-width="230">
        <template #default="{ row }">
          <p>{{ row.supplier_name }}</p>
          <p class="text-12px text-secondary">{{ row.payee.bank }} {{ row.payee.number }}</p>
        </template>
      </ElTableColumn>
      <ElTableColumn label="哪家付" prop="buyer_name" width="90" show-overflow-tooltip />
      <ElTableColumn label="品名" prop="product_name" min-width="130" show-overflow-tooltip />
      <ElTableColumn label="申请" width="110">
        <template #default="{ row }">
          <p>{{ row.applied_by }}</p>
          <p class="text-12px text-secondary">{{ formatDate(row.applied_at) }}</p>
        </template>
      </ElTableColumn>
      <ElTableColumn label="说明" min-width="200">
        <template #default="{ row }">
          <p v-if="row.note">{{ row.note }}</p>
          <p v-if="row.warnings.length" class="text-12px text-warning">{{ row.warnings.join('；') }}</p>
          <p v-if="row.approval_error" class="text-12px text-danger">没发到钉钉：{{ row.approval_error }}</p>
          <p v-if="row.in_dingtalk && row.status === 'PENDING' && !row.approval_error" class="text-12px text-secondary">
            {{ row.status_label }}
          </p>
          <p v-if="row.robot_error" class="text-12px text-danger">没发到钉钉群：{{ row.robot_error }}</p>
          <p v-if="row.reason" class="text-12px text-danger">
            {{ row.status === 'REJECTED' ? `${row.decided_by || '钉钉'}退回：` : '' }}{{ row.reason }}
          </p>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="status === 'APPROVED' || status === 'PAID'" label="批的人" width="90">
        <template #default="{ row }">{{ row.decided_by || (row.in_dingtalk ? '钉钉' : '') }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="status === 'PAID'" label="付款日期" width="110">
        <template #default="{ row }">{{ formatDate(row.paid_on) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="status === 'PAID'" label="回单" width="120">
        <template #default="{ row }">
          <FilePicker v-if="row.receipts.length" :model-value="row.receipts" label="回单" tiny readonly />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="status === 'CLOSED'" label="状态" width="90">
        <template #default="{ row }">
          <StatusTag :label="row.status_label" :tone="paymentTone[(row as Payment).status]" />
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="status !== 'CLOSED'" label="操作" width="240" fixed="right">
        <template #default="{ row }">
          <div class="actions">
            <template v-for="action in (row as Payment).allowed_actions" :key="action">
              <ElButton
                v-if="action === 'approve'"
                size="small"
                type="primary"
                :loading="busy === row.id + action"
                @click="act(row, action)"
              >
                同意
              </ElButton>
              <ElButton v-else-if="action === 'reject'" size="small" @click="reject(row)">退回</ElButton>
              <ElButton v-else-if="action === 'pay'" size="small" type="primary" @click="payDialog?.open(row)">
                登记付款
              </ElButton>
              <ElButton v-else-if="action === 'undo'" size="small" @click="undo(row)">登记错了</ElButton>
              <ElButton v-else size="small" :loading="busy === row.id + action" @click="act(row, action)">
                {{ action === 'withdraw' ? '撤回' : row.approval_error ? '重发到钉钉' : '重发到群' }}
              </ElButton>
            </template>
          </div>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ EMPTY[status] }}</strong>
      </template>
    </ListTable>
    <PayDialog ref="payDialog" @saved="list.load" />
  </ListPage>
</template>

<style scoped lang="scss">
.payment-tabs {
  flex: none;
  padding: 0 20px;

  :deep(.el-tabs__header) {
    margin: 0;
  }
}

.actions {
  display: flex;
  gap: 8px;

  .el-button {
    margin-left: 0;
  }
}

.text-warning {
  color: var(--erp-color-warning);
}

.text-danger {
  color: var(--erp-color-danger);
}
</style>
