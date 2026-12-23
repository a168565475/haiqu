<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { deleteFinanceSubject, fetchFinanceSubjects, updateFinanceSubject } from '@/api/financeSubjects';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import { useAuthStore } from '@/stores/auth';
import type { FinanceSubject } from '@/types/financeSubjects';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import { requestMessage } from '../shared/request-error';
import { useFinanceList } from '../shared/use-finance-list';
import { confirmImpact } from './confirm-impact';
import SubjectDialog from './modules/subject-dialog.vue';
import SubjectTable from './modules/subject-table.vue';
import TreeDialog from './modules/tree-dialog.vue';
import { levelLabels } from './subject-labels';
import type { SubjectAction } from './subject-labels';
import { useSubjectEditor } from './use-subject-editor';
import { useSubjectTree } from './use-subject-tree';

const auth = useAuthStore();
const can = (action: string) =>
  auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_accountingsubject`);

/** 默认只看末级科目；ALL 表示全部层级，要和“没选”区分开 */
const ALL_LEVELS = 'ALL';
const list = useFinanceList<FinanceSubject, { q: string; level: string; status: string }>({
  filters: () => ({ q: '', level: '3', status: '' }),
  allowed: () => can('view'),
  fetch: ({ filters, page, pageSize }, signal) =>
    fetchFinanceSubjects(
      {
        page,
        page_size: pageSize,
        q: filters.q,
        ...(filters.status ? { status: filters.status as FinanceSubject['status'] } : {}),
        ...(filters.level && filters.level !== ALL_LEVELS ? { level: Number(filters.level) } : {})
      },
      signal
    )
});
const { rows, total, loading, error, draft, state, forbidden, notice } = list;
const filtered = computed(() => Boolean(state.filters.q || state.filters.status));
const emptyText = computed(() => {
  if (filtered.value) return '没有匹配科目';
  return `暂无${levelLabels[Number(state.filters.level) - 1] ?? '科目'}`;
});

const tree = useSubjectTree();
const { openTree } = tree;

async function refreshAfterMutation() {
  await list.load();
  await tree.refreshTree();
}

const editor = useSubjectEditor(can, refreshAfterMutation);
const { openEditor } = editor;
useUnsavedChanges(editor.pendingContent);

const busy = ref(false);

async function confirmDelete(row: FinanceSubject) {
  try {
    await ElMessageBox.confirm(`删除未引用叶科目“${row.full_path}”？`, '删除会计科目', {
      confirmButtonText: '确认',
      cancelButtonText: '取消',
      type: 'warning'
    });
    return true;
  } catch {
    return false;
  }
}

async function toggle(row: FinanceSubject) {
  const status = row.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE';
  if (!(await confirmImpact(row, row.name, status))) return;
  await updateFinanceSubject(row.id, { status }, row.etag);
  ElMessage.success('科目状态已更新');
  await refreshAfterMutation();
}

async function remove(row: FinanceSubject) {
  if (!(await confirmDelete(row))) return;
  await deleteFinanceSubject(row.id, row.etag);
  if (rows.value.length === 1 && state.page > 1) state.page -= 1;
  if (tree.treeRows.value.length === 1 && tree.treePage.value > 1) tree.treePage.value -= 1;
  ElMessage.success('科目已删除');
  await refreshAfterMutation();
}

async function mutateRow(action: 'toggle' | 'delete', row: FinanceSubject) {
  if (busy.value || !can(action === 'delete' ? 'delete' : 'change')) return;
  if (action === 'delete' && !row.can_delete) {
    ElMessage.warning(row.delete_block_reason || '不可删除');
    return;
  }
  busy.value = true;
  try {
    await (action === 'delete' ? remove(row) : toggle(row));
  } catch (cause) {
    notice.value = `${requestMessage(cause)} 请刷新核对。`;
    tree.treeError.value = notice.value;
  } finally {
    busy.value = false;
  }
}

function runAction(name: SubjectAction, row: FinanceSubject) {
  if (name === 'expand') tree.expandTree(row);
  else if (name === 'detail' || name === 'edit') openEditor(name, row);
  else mutateRow(name, row);
}

onMounted(list.load);
</script>

<template>
  <NoAccess v-if="!can('view') || forbidden" message="没有会计科目查看权限，请联系授权管理员。" />
  <ListPage v-else title="会计科目">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton @click="openTree">维护上级分类</ElButton>
      <ElButton v-if="can('add')" type="primary" :icon="Plus" @click="openEditor('create')">新增科目</ElButton>
    </template>
    <template #notice><ListNotice :message="notice" @retry="list.load" /></template>
    <template #filters>
      <ListFilters label="筛选会计科目" @search="list.search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          label="搜索完整路径或科目名称"
          placeholder="完整路径 / 科目名称"
          @search="list.search"
        />
        <ElSelect v-model="draft.level" aria-label="筛选层级">
          <ElOption label="层级：全部" :value="ALL_LEVELS" />
          <ElOption v-for="(label, index) in levelLabels" :key="label" :label="label" :value="String(index + 1)" />
        </ElSelect>
        <ElSelect v-model="draft.status" aria-label="筛选状态" placeholder="自身状态：全部" clearable>
          <ElOption label="启用" value="ACTIVE" />
          <ElOption label="停用" value="INACTIVE" />
        </ElSelect>
        <span class="text-secondary">费用类型 → 一级科目 → 二级科目；同名科目按完整路径区分</span>
      </ListFilters>
    </template>

    <SubjectTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      :busy="busy"
      :can-change="can('change')"
      :can-delete="can('delete')"
      @action="runAction"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <template #empty>
        <strong class="text-ink font-600">{{ emptyText }}</strong>
        <ElButton v-if="filtered" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="can('add')" type="primary" @click="openEditor('create')">新增科目</ElButton>
      </template>
    </SubjectTable>

    <TreeDialog :tree="tree" :busy="busy" :can-change="can('change')" :can-delete="can('delete')" @action="runAction" />
    <SubjectDialog :editor="editor" />
  </ListPage>
</template>
