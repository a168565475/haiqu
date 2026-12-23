<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { deleteFinanceStatement, fetchFinanceStatement, fetchFinanceStatements } from '@/api/financeStatements';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { FinanceStatement, FinanceStatementQuery } from '@/types/financeStatements';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import { documentTag } from '../shared/receipt/receipt-labels';
import { useFinanceList } from '../shared/use-finance-list';
import { useRecordRemoval } from '../shared/use-record-removal';
import StatementDialog from './modules/statement-dialog.vue';
import VoidDialog from './modules/void-dialog.vue';
import { settlementTag } from './statement-labels';
import { useStatementEditor } from './use-statement-editor';
import { useStatementVoid } from './use-statement-void';

const auth = useAuthStore();
const can = (action: string) =>
  auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_receivablestatement`);

const list = useFinanceList<FinanceStatement, { q: string; status: string; settlement_status: string }>({
  filters: () => ({ q: '', status: '', settlement_status: '' }),
  allowed: () => can('view'),
  fetch: ({ filters, page, pageSize }, signal) =>
    fetchFinanceStatements(
      {
        page,
        page_size: pageSize,
        q: filters.q,
        ...(filters.status ? { status: filters.status as FinanceStatementQuery['status'] } : {}),
        ...(filters.settlement_status
          ? { settlement_status: filters.settlement_status as FinanceStatementQuery['settlement_status'] }
          : {})
      },
      signal
    )
});
const { rows, total, loading, error, draft, state, hasFilters, forbidden, notice } = list;

const editor = useStatementEditor(can, list.load);
const { openEditor, closeEditor, refreshDetail } = editor;
const voiding = useStatementVoid(() => can('void'), list.load);
const { voidOpen, voidReason, voidBusy, startVoid } = voiding;
useUnsavedChanges(() => [editor.pendingContent(), voidOpen.value ? voidReason.value : '']);

const deleting = ref('');
const { deleteRecord } = useRecordRemoval<FinanceStatement>({
  label: '对账单',
  busy: deleting,
  allowed: () => can('delete') && !voidBusy.value && !editor.submitting.value,
  read: fetchFinanceStatement,
  remove: deleteFinanceStatement,
  reload: list.load,
  blockedText: '仅可删除已作废且没有关联收款的对账单，请先删除关联收款。',
  confirmText: row =>
    `确定彻底删除对账单 ${row.number}？删除后无法恢复。必须先删除全部关联收款；订金须先删除引用它的货款。`,
  closeDetail: closeEditor,
  refreshDetail
});

const moneyColumns = [
  { key: 'amount', label: '对账金额（元）' },
  { key: 'settled_amount', label: '已核销' },
  { key: 'discount_amount', label: '有效折让' },
  { key: 'outstanding_amount', label: '未付' },
  { key: 'available_deposit_amount', label: '可用订金' }
];

type ActionKey = 'detail' | 'edit' | 'void' | 'delete';

function rowActions(row: FinanceStatement): Array<RowAction<ActionKey>> {
  const disabled = Boolean(deleting.value);
  const reason = row.blocked_reason || '';
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '详情', disabled }];
  if (can('change')) {
    actions.push({ key: 'edit', label: '编辑', disabled: disabled || !row.can_edit, title: reason });
  }
  if (can('void')) {
    actions.push({
      key: 'void',
      label: row.can_void ? '作废' : '不可作废',
      danger: true,
      divided: true,
      disabled: disabled || !row.can_void,
      title: reason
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

function command(action: ActionKey, row: FinanceStatement) {
  if (deleting.value) return;
  if (action === 'delete') deleteRecord(row);
  else if (action === 'void') startVoid(row);
  else openEditor(action, row);
}

onMounted(list.load);
</script>

<template>
  <NoAccess v-if="!can('view') || forbidden" message="没有应收对账单查看权限，请联系授权管理员。" />
  <ListPage v-else title="应收对账单">
    <template v-if="can('add')" #actions>
      <ElButton type="primary" :icon="Plus" @click="openEditor('create')">新增对账单</ElButton>
    </template>
    <template #notice><ListNotice :message="notice" @retry="list.load" /></template>
    <template #filters>
      <ListFilters label="筛选应收对账单" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索对账单、任务号或业务员"
          placeholder="对账单 / 任务号 / 业务员"
          @search="list.search"
        />
        <ElSelect v-model="draft.status" aria-label="单据状态" placeholder="状态：全部" clearable>
          <ElOption label="有效" value="ACTIVE" />
          <ElOption label="已作废" value="VOID" />
        </ElSelect>
        <ElSelect v-model="draft.settlement_status" aria-label="结算进度" placeholder="结算：全部" clearable>
          <ElOption label="未结清" value="UNSETTLED" />
          <ElOption label="部分结清" value="PARTIAL" />
          <ElOption label="已结清" value="SETTLED" />
        </ElSelect>
        <span class="text-secondary">金额单位：元</span>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="对账数据加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="number" label="对账单号" min-width="165" fixed="left" show-overflow-tooltip />
      <ElTableColumn prop="task_number" label="生产任务单" min-width="150" show-overflow-tooltip />
      <ElTableColumn prop="salesperson.name" label="业务员" min-width="96" show-overflow-tooltip />
      <ElTableColumn prop="source_order_date" label="来源日期" width="112" />
      <ElTableColumn
        v-for="column in moneyColumns"
        :key="column.key"
        :prop="column.key"
        :label="column.label"
        min-width="124"
        align="right"
      />
      <ElTableColumn label="结算进度" width="100">
        <template #default="{ row }"><StatusTag v-bind="settlementTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="单据状态" width="92">
        <template #default="{ row }"><StatusTag v-bind="documentTag(row.status)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <RowActions :label="`选择 ${row.number} 的操作`" :actions="rowActions(row)" @select="command($event, row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有匹配的对账单' : '暂无应收对账单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="can('add')" type="primary" @click="openEditor('create')">新增对账单</ElButton>
      </template>
    </ListTable>
  </ListPage>

  <StatementDialog :editor="editor" />
  <VoidDialog :voiding="voiding" />
</template>
