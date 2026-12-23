<script setup lang="ts">
import ListTable from '@/components/list/list-table.vue';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { FinanceSubject } from '@/types/financeSubjects';
import { activeTag } from '../../shared/status';
import { effectiveTag } from '../subject-labels';
import type { SubjectAction } from '../subject-labels';

/** 科目表格：主列表和上级分类窗口共用，窗口里多一列下级 */
const props = defineProps<{
  rows: FinanceSubject[];
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  busy: boolean;
  canChange: boolean;
  canDelete: boolean;
  tree?: boolean;
}>();
const emit = defineEmits<{
  action: [action: SubjectAction, row: FinanceSubject];
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
}>();
defineSlots<{ empty: () => unknown }>();

function rowActions(row: FinanceSubject): Array<RowAction<SubjectAction>> {
  const disabled = props.busy;
  const actions: Array<RowAction<SubjectAction>> = [{ key: 'detail', label: '详情', disabled }];
  if (props.canChange) {
    actions.push(
      { key: 'edit', label: '编辑', disabled },
      { key: 'toggle', label: row.status === 'ACTIVE' ? '停用' : '启用', disabled }
    );
  }
  if (props.canDelete) {
    actions.push({
      key: 'delete',
      label: row.can_delete ? '删除' : '含下级，不可删除',
      danger: true,
      divided: true,
      disabled: disabled || !row.can_delete,
      title: row.delete_block_reason || ''
    });
  }
  return actions;
}
</script>

<template>
  <ListTable
    :rows="rows"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :loading="loading"
    :error="error"
    error-title="会计科目加载失败"
    @retry="emit('retry')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
  >
    <ElTableColumn label="费用类型" min-width="120" show-overflow-tooltip>
      <template #default="{ row }">{{ row.path_names[0] }}</template>
    </ElTableColumn>
    <ElTableColumn label="一级科目" min-width="120" show-overflow-tooltip>
      <template #default="{ row }">{{ row.path_names[1] || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="二级科目" min-width="140" show-overflow-tooltip>
      <template #default="{ row }">{{ row.path_names[2] || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn prop="full_path" label="完整路径" min-width="240" show-overflow-tooltip />
    <ElTableColumn label="自身状态" width="92">
      <template #default="{ row }"><StatusTag v-bind="activeTag(row.status)" /></template>
    </ElTableColumn>
    <ElTableColumn label="有效状态" min-width="150">
      <template #default="{ row }">
        <StatusTag v-bind="effectiveTag(row)" :title="row.blocked_by_ancestor || ''" />
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="tree" label="下级" width="110">
      <template #default="{ row }">
        <ElButton v-if="row.level < 3" link type="primary" @click="emit('action', 'expand', row)">
          {{ row.child_count }} 项 · 展开
        </ElButton>
        <span v-else>末级</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="132" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`选择 ${row.full_path} 的操作`"
          :actions="rowActions(row)"
          @select="emit('action', $event, row)"
        />
      </template>
    </ElTableColumn>
    <template #empty><slot name="empty" /></template>
  </ListTable>
</template>
