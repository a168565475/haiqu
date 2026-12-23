<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus } from '@element-plus/icons-vue';
import {
  deleteFinanceReceipt,
  fetchFinanceReceipt,
  fetchFinanceReceipts,
  voidFinanceReceipt
} from '@/api/financeReceipts';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { Receipt, ReceiptStatus, ReceiptType } from '@/types/financeReceipts';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import ReceiptDetailDialog from '../shared/receipt/receipt-detail-dialog.vue';
import ReceiptEditor from '../shared/receipt/receipt-editor.vue';
import {
  documentTag,
  receiptDeleteBlocked,
  receiptDeleteText,
  receiptTypeText
} from '../shared/receipt/receipt-labels';
import { useReceiptDetail } from '../shared/receipt/use-receipt-detail';
import { httpStatus, requestMessage } from '../shared/request-error';
import { useFinanceList } from '../shared/use-finance-list';
import { useRecordRemoval } from '../shared/use-record-removal';

const route = useRoute();
const auth = useAuthStore();
const can = (action: string) => auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_receipt`);

// 类型筛选在地址栏里叫 type；receipt_type 已用来指定打开哪种登记窗口
const list = useFinanceList<Receipt, { q: string; type: string; status: string }>({
  filters: () => ({ q: '', type: '', status: '' }),
  allowed: () => can('view'),
  fetch: ({ filters, page, pageSize }, signal) =>
    fetchFinanceReceipts(
      {
        page,
        page_size: pageSize,
        q: filters.q,
        ...(filters.status ? { status: filters.status as ReceiptStatus } : {}),
        ...(filters.type ? { receipt_type: filters.type as ReceiptType } : {})
      },
      signal
    )
});
const { rows, total, loading, error, draft, state, hasFilters, forbidden, notice } = list;

const editor = ref(false);
const receiptType = ref<ReceiptType>('DEPOSIT');
const initialStatementId = ref<string>();

function create(value: ReceiptType, statementId?: string) {
  if (!can('add')) return;
  receiptType.value = value;
  initialStatementId.value = statementId;
  editor.value = true;
}

const busyRow = ref('');
const { detail, record, detailLoading, detailError, openDetail, closeDetail, refreshDetail } = useReceiptDetail();
const { deleteRecord } = useRecordRemoval<Receipt>({
  label: '收款单',
  busy: busyRow,
  allowed: () => can('delete'),
  read: fetchFinanceReceipt,
  remove: deleteFinanceReceipt,
  reload: list.load,
  blockedText: receiptDeleteBlocked,
  confirmText: receiptDeleteText,
  closeDetail,
  refreshDetail
});

async function askVoidReason(row: Receipt) {
  const effect = row.receipt_type === 'GOODS' ? '本单使用的订金将恢复可用。' : '已使用订金必须先作废关联货款。';
  try {
    const result = await ElMessageBox.prompt(
      `作废 ${row.number} 将撤回本单资金影响，保留历史记录。${effect}`,
      '作废收款',
      {
        confirmButtonText: '确认作废',
        cancelButtonText: '取消',
        inputPlaceholder: '填写作废原因',
        inputValidator: value =>
          (Boolean(value?.trim()) && value.trim().length <= 500) || '请填写不超过 500 字的作废原因'
      }
    );
    return result.value.trim();
  } catch {
    return '';
  }
}

async function voidRecord(row: Receipt) {
  if (!can('void') || !row.can_void || busyRow.value) return;
  const reason = await askVoidReason(row);
  if (!reason) return;
  busyRow.value = row.id;
  try {
    const value = await voidFinanceReceipt(row.id, reason, row.etag);
    if (record.value?.id === value.id) record.value = value;
    ElMessage.success(value.changed ? '收款已作废。' : '收款已是作废状态。');
    await list.load();
  } catch (cause) {
    ElMessage.error(requestMessage(cause));
    if (httpStatus(cause) === 412) await openDetail(row);
  } finally {
    busyRow.value = '';
  }
}

type ActionKey = 'detail' | 'void' | 'delete';

function rowActions(row: Receipt): Array<RowAction<ActionKey>> {
  const disabled = Boolean(busyRow.value);
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '详情', disabled }];
  if (can('void')) {
    actions.push({
      key: 'void',
      label: row.can_void ? '作废' : '不可作废',
      danger: true,
      divided: true,
      disabled: disabled || !row.can_void,
      title: row.blocked_reason || ''
    });
  }
  if (can('delete') && row.status === 'VOID') {
    actions.push({
      key: 'delete',
      label: '彻底删除',
      danger: true,
      divided: true,
      disabled: disabled || !row.can_delete,
      title: row.delete_block_reason || ''
    });
  }
  return actions;
}

function command(action: ActionKey, row: Receipt) {
  if (busyRow.value) return;
  if (action === 'detail') openDetail(row);
  else if (action === 'delete') deleteRecord(row);
  else voidRecord(row);
}

onMounted(list.load);
watch(
  () => route.query.statement_id,
  id => {
    if (typeof id === 'string') create(route.query.receipt_type === 'GOODS' ? 'GOODS' : 'DEPOSIT', id);
  },
  { immediate: true }
);
</script>

<template>
  <NoAccess v-if="!can('view') || forbidden" message="没有收款查看权限，请联系授权管理员。" />
  <ListPage v-else title="收款确认单">
    <template v-if="can('add')" #actions>
      <ElButton type="primary" plain :icon="Plus" @click="create('GOODS')">登记货款</ElButton>
      <ElButton type="primary" :icon="Plus" @click="create('DEPOSIT')">登记订金</ElButton>
    </template>
    <template #notice><ListNotice :message="notice" @retry="list.load" /></template>
    <template #filters>
      <ListFilters label="筛选收款" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索收款单、对账单或生产任务"
          placeholder="收款单 / 对账单 / 生产任务"
          @search="list.search"
        />
        <ElSelect v-model="draft.type" aria-label="收款类型筛选" placeholder="类型：全部" clearable>
          <ElOption label="订金" value="DEPOSIT" />
          <ElOption label="货款" value="GOODS" />
        </ElSelect>
        <ElSelect v-model="draft.status" aria-label="收款状态筛选" placeholder="状态：全部" clearable>
          <ElOption label="有效" value="ACTIVE" />
          <ElOption label="已作废" value="VOID" />
        </ElSelect>
        <span class="text-secondary">金额为人民币；已作废记录可按权限彻底删除</span>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="收款记录加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="number" label="收款单号" min-width="165" fixed="left" show-overflow-tooltip />
      <ElTableColumn label="收款类型" width="84">
        <template #default="{ row }">{{ receiptTypeText(row.receipt_type) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="statement_snapshot.task_number" label="生产任务" min-width="140" show-overflow-tooltip />
      <ElTableColumn prop="statement_snapshot.number" label="所属对账单" min-width="165" show-overflow-tooltip />
      <ElTableColumn label="业务员" min-width="90" show-overflow-tooltip>
        <template #default="{ row }">{{ row.statement_snapshot.salesperson_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="cash_amount" label="实际到账" min-width="120" align="right" />
      <ElTableColumn prop="fee_amount" label="手续费" min-width="96" align="right" />
      <ElTableColumn prop="allocated_deposit_amount" label="订金抵扣" min-width="110" align="right" />
      <ElTableColumn prop="discount_amount" label="折让" min-width="96" align="right" />
      <ElTableColumn prop="settled_amount" label="本单核销" min-width="120" align="right" />
      <ElTableColumn label="单据状态" width="92">
        <template #default="{ row }"><StatusTag v-bind="documentTag(row.status)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <RowActions :label="`选择 ${row.number} 的操作`" :actions="rowActions(row)" @select="command($event, row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有匹配的收款' : '暂无收款记录' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="can('add')" type="primary" @click="create('DEPOSIT')">登记订金</ElButton>
      </template>
    </ListTable>
  </ListPage>

  <ReceiptEditor
    v-model="editor"
    :receipt-type="receiptType"
    :initial-statement-id="initialStatementId"
    @saved="list.load"
  />
  <ReceiptDetailDialog
    v-model="detail"
    :record="record"
    :loading="detailLoading"
    :error="detailError"
    @close="closeDetail()"
  >
    <template v-if="record" #actions>
      <ElButton
        v-if="can('void') && record.can_void"
        type="danger"
        :loading="busyRow === record.id"
        @click="voidRecord(record)"
      >
        作废
      </ElButton>
      <ElButton
        v-if="can('delete') && record.status === 'VOID'"
        type="danger"
        :loading="busyRow === record.id"
        :disabled="Boolean(busyRow) || !record.can_delete"
        :title="record.delete_block_reason || ''"
        @click="deleteRecord(record)"
      >
        彻底删除
      </ElButton>
    </template>
  </ReceiptDetailDialog>
</template>
