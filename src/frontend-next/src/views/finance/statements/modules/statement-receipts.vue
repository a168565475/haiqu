<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { deleteFinanceReceipt, fetchFinanceReceipt } from '@/api/financeReceipts';
import { fetchFinanceStatementReceipts } from '@/api/financeStatements';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { Receipt, ReceiptType } from '@/types/financeReceipts';
import type { FinanceStatement } from '@/types/financeStatements';
import ReceiptDetailDialog from '../../shared/receipt/receipt-detail-dialog.vue';
import ReceiptEditor from '../../shared/receipt/receipt-editor.vue';
import {
  documentTag,
  receiptDeleteBlocked,
  receiptDeleteText,
  receiptTypeText
} from '../../shared/receipt/receipt-labels';
import { useReceiptDetail } from '../../shared/receipt/use-receipt-detail';
import { requestMessage } from '../../shared/request-error';
import { useRecordRemoval } from '../../shared/use-record-removal';

/** 对账单详情里的收款历史，可直接登记订金或货款 */
const props = defineProps<{ statement: FinanceStatement }>();
const emit = defineEmits<{ changed: [] }>();

const PAGE_SIZE = 20;
const auth = useAuthStore();
const can = (action: string) => auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_receipt`);
const rows = ref<Receipt[]>([]);
const page = ref(1);
const total = ref(0);
const loading = ref(false);
const error = ref('');
const editorOpen = ref(false);
const receiptType = ref<ReceiptType>('DEPOSIT');
const editor = ref<InstanceType<typeof ReceiptEditor>>();
let controller: AbortController | undefined;

async function load(nextPage = page.value) {
  if (!can('view')) return;
  page.value = nextPage;
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  try {
    const result = await fetchFinanceStatementReceipts(props.statement.id, nextPage, request.signal);
    if (controller !== request) return;
    rows.value = result.data;
    total.value = result.meta.total;
    page.value = result.meta.page;
  } catch (cause) {
    if (controller !== request || isCancel(cause)) return;
    const reason = requestMessage(cause, '收款记录读取失败，请重试。');
    error.value = rows.value.length ? `刷新失败，保留上次记录。${reason}` : reason;
  } finally {
    if (controller === request) loading.value = false;
  }
}

function register(type: ReceiptType) {
  if (!can('add') || props.statement.status !== 'ACTIVE') return;
  receiptType.value = type;
  editorOpen.value = true;
}

function saved() {
  load();
  emit('changed');
}

const deleting = ref('');
const { detail, record, detailLoading, detailError, openDetail, closeDetail, refreshDetail } = useReceiptDetail();
const { deleteRecord } = useRecordRemoval<Receipt>({
  label: '收款单',
  busy: deleting,
  allowed: () => can('delete'),
  read: fetchFinanceReceipt,
  remove: deleteFinanceReceipt,
  reload: load,
  blockedText: receiptDeleteBlocked,
  confirmText: receiptDeleteText,
  closeDetail,
  refreshDetail,
  onGone: () => emit('changed'),
  context: () => props.statement.id
});

type ActionKey = 'detail' | 'delete';

function rowActions(row: Receipt): Array<RowAction<ActionKey>> {
  const disabled = Boolean(deleting.value);
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '详情', disabled }];
  if (can('delete') && row.status === 'VOID') {
    actions.push({
      key: 'delete',
      label: '彻底删除',
      danger: true,
      disabled: disabled || !row.can_delete,
      title: row.delete_block_reason || ''
    });
  }
  return actions;
}

function command(action: ActionKey, row: Receipt) {
  if (deleting.value) return;
  if (action === 'delete') deleteRecord(row);
  else openDetail(row);
}

async function confirmLeave() {
  if (deleting.value) {
    ElMessage.warning('删除请求尚未完成，请稍候。');
    return false;
  }
  if (!editorOpen.value) return true;
  return (await editor.value?.confirmLeave()) ?? false;
}

watch(
  () => props.statement.id,
  () => {
    closeDetail();
    rows.value = [];
    total.value = 0;
    load(1);
  },
  { immediate: true }
);
onBeforeUnmount(() => {
  controller?.abort();
  controller = undefined;
});
defineExpose({ confirmLeave });
</script>

<template>
  <section class="flex-col gap-8px" aria-label="收款历史">
    <header class="flex-y-center gap-12px">
      <h3 class="text-14px font-600">收款历史</h3>
      <span class="text-secondary">含有效及作废记录；作废记录不计入当前余额。</span>
      <div v-if="can('add') && statement.status === 'ACTIVE'" class="ml-auto flex gap-8px">
        <ElButton @click="register('DEPOSIT')">登记订金</ElButton>
        <ElButton type="primary" @click="register('GOODS')">登记货款</ElButton>
      </div>
    </header>
    <p v-if="!can('view')">没有收款查看权限。</p>
    <template v-else>
      <ElAlert v-if="error" :title="error" type="error" :closable="false">
        <ElButton link type="primary" @click="load()">重试</ElButton>
      </ElAlert>
      <ElTable v-loading="loading" :data="rows" row-key="id">
        <ElTableColumn prop="number" label="收款单号" min-width="165" />
        <ElTableColumn label="类型" width="70">
          <template #default="{ row }">{{ receiptTypeText(row.receipt_type) }}</template>
        </ElTableColumn>
        <ElTableColumn prop="cash_amount" label="实际到账（元）" min-width="130" align="right" />
        <ElTableColumn prop="settled_amount" label="本单核销（元）" min-width="130" align="right" />
        <ElTableColumn prop="discount_amount" label="折让（元）" min-width="110" align="right" />
        <ElTableColumn label="状态" width="90">
          <template #default="{ row }"><StatusTag v-bind="documentTag(row.status)" /></template>
        </ElTableColumn>
        <ElTableColumn label="收款人" min-width="100" show-overflow-tooltip>
          <template #default="{ row }">{{ row.operator.name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <RowActions
              :label="`选择 ${row.number} 的操作`"
              :actions="rowActions(row)"
              @select="command($event, row)"
            />
          </template>
        </ElTableColumn>
        <template #empty>
          <span v-if="loading">正在读取收款历史…</span>
          <span v-else-if="error">收款历史尚未成功加载</span>
          <span v-else>尚无收款记录</span>
        </template>
      </ElTable>
      <ElPagination
        v-if="total > PAGE_SIZE"
        class="self-end"
        :current-page="page"
        :total="total"
        :page-size="PAGE_SIZE"
        layout="prev, pager, next"
        @current-change="load"
      />
    </template>
    <ReceiptEditor
      ref="editor"
      v-model="editorOpen"
      :receipt-type="receiptType"
      :initial-statement-id="statement.id"
      @saved="saved"
    />
    <ReceiptDetailDialog
      v-model="detail"
      :record="record"
      :loading="detailLoading"
      :error="detailError"
      @close="closeDetail()"
    >
      <template v-if="record && can('delete') && record.status === 'VOID'" #actions>
        <ElButton
          type="danger"
          :loading="deleting === record.id"
          :disabled="Boolean(deleting) || !record.can_delete"
          :title="record.delete_block_reason || ''"
          @click="deleteRecord(record)"
        >
          彻底删除
        </ElButton>
      </template>
    </ReceiptDetailDialog>
  </section>
</template>
