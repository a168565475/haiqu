<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { deleteFinanceAccount, fetchFinanceAccounts, updateFinanceAccount } from '@/api/financeAccounts';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { FinanceAccount } from '@/types/financeAccounts';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import { requestMessage } from '../shared/request-error';
import { activeTag } from '../shared/status';
import { useFinanceList } from '../shared/use-finance-list';
import AccountDialog from './modules/account-dialog.vue';
import { useAccountEditor } from './use-account-editor';

const auth = useAuthStore();
const can = (action: string) =>
  auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_financeaccount`);

const list = useFinanceList<FinanceAccount, { q: string; status: string }>({
  filters: () => ({ q: '', status: '' }),
  allowed: () => can('view'),
  fetch: ({ filters, page, pageSize }, signal) =>
    fetchFinanceAccounts(
      {
        page,
        page_size: pageSize,
        q: filters.q,
        ...(filters.status ? { status: filters.status as FinanceAccount['status'] } : {})
      },
      signal
    )
});
const { rows, total, loading, error, draft, state, hasFilters, forbidden, notice } = list;

const editor = useAccountEditor(can, list.load);
const { openEditor } = editor;
useUnsavedChanges(editor.pendingContent);

const busyRow = ref('');

function confirmText(action: 'toggle' | 'delete', row: FinanceAccount) {
  if (action === 'delete') return `删除未引用账户“${row.name}”？此操作不能撤销。`;
  if (row.status === 'ACTIVE') return `停用“${row.name}”后将不能用于新收款，历史记录保留。`;
  return `重新启用“${row.name}”？`;
}

async function applyMutation(action: 'toggle' | 'delete', row: FinanceAccount) {
  if (action === 'delete') {
    await deleteFinanceAccount(row.id, row.etag);
    return '账户已删除';
  }
  const status = row.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE';
  await updateFinanceAccount(row.id, { status }, row.etag);
  return status === 'ACTIVE' ? '账户已启用' : '账户已停用';
}

async function mutateRow(action: 'toggle' | 'delete', row: FinanceAccount) {
  if (busyRow.value || !can(action === 'delete' ? 'delete' : 'change')) return;
  if (action === 'delete' && !row.can_delete) {
    ElMessage.warning(row.delete_block_reason || '已引用账户不可删除。');
    return;
  }
  try {
    await ElMessageBox.confirm(confirmText(action, row), action === 'delete' ? '删除公司账户' : '更改账户状态', {
      confirmButtonText: '确认',
      cancelButtonText: '取消',
      type: 'warning'
    });
  } catch {
    return;
  }
  busyRow.value = row.id;
  try {
    ElMessage.success(await applyMutation(action, row));
    if (action === 'delete' && rows.value.length === 1 && state.page > 1) state.page -= 1;
    await list.load();
  } catch (cause) {
    notice.value = `${requestMessage(cause)} 请刷新列表核对当前状态。`;
  } finally {
    busyRow.value = '';
  }
}

type ActionKey = 'detail' | 'edit' | 'toggle' | 'delete';

function rowActions(row: FinanceAccount): Array<RowAction<ActionKey>> {
  const disabled = Boolean(busyRow.value);
  const actions: Array<RowAction<ActionKey>> = [{ key: 'detail', label: '详情', disabled }];
  if (can('change')) {
    actions.push(
      { key: 'edit', label: '编辑', disabled },
      { key: 'toggle', label: row.status === 'ACTIVE' ? '停用' : '启用', disabled }
    );
  }
  if (can('delete')) {
    actions.push({
      key: 'delete',
      label: row.can_delete ? '删除' : '已引用，不可删除',
      danger: true,
      divided: true,
      disabled: disabled || !row.can_delete,
      title: row.delete_block_reason || ''
    });
  }
  return actions;
}

function command(action: ActionKey, row: FinanceAccount) {
  if (action === 'detail' || action === 'edit') openEditor(action, row);
  else mutateRow(action, row);
}

onMounted(list.load);
</script>

<template>
  <NoAccess v-if="!can('view') || forbidden" message="没有公司账户查看权限，请联系授权管理员。" />
  <ListPage v-else title="公司账户信息">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton v-if="can('add')" type="primary" :icon="Plus" @click="openEditor('create')">新增账户</ElButton>
    </template>
    <template #notice><ListNotice :message="notice" @retry="list.load" /></template>
    <template #filters>
      <ListFilters label="筛选公司账户" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索账户编码、名称或账号"
          placeholder="编码 / 名称 / 账号"
          @search="list.search"
        />
        <ElSelect v-model="draft.status" aria-label="筛选状态" placeholder="状态：全部" clearable>
          <ElOption label="启用" value="ACTIVE" />
          <ElOption label="停用" value="INACTIVE" />
        </ElSelect>
        <span class="text-secondary">仅本公司账户；人民币收款只选启用的 CNY 账户</span>
      </ListFilters>
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="公司账户加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="account_type" label="账户类型" min-width="110" show-overflow-tooltip />
      <ElTableColumn prop="code" label="账户编码" min-width="140" show-overflow-tooltip />
      <ElTableColumn prop="category" label="账户类别" min-width="110" show-overflow-tooltip />
      <ElTableColumn prop="name" label="账户名称" min-width="220" show-overflow-tooltip />
      <ElTableColumn label="账户账号" min-width="240">
        <template #default="{ row }">
          <span class="select-text break-all tabular-nums">{{ row.account_number }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="账户状态" width="96">
        <template #default="{ row }"><StatusTag v-bind="activeTag(row.status)" /></template>
      </ElTableColumn>
      <ElTableColumn prop="currency_code" label="币种" width="80" />
      <ElTableColumn label="操作" width="132" fixed="right">
        <template #default="{ row }">
          <RowActions :label="`选择 ${row.name} 的操作`" :actions="rowActions(row)" @select="command($event, row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有匹配账户' : '暂无公司账户' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="can('add')" type="primary" @click="openEditor('create')">新增账户</ElButton>
      </template>
    </ListTable>

    <AccountDialog :editor="editor" />
  </ListPage>
</template>
