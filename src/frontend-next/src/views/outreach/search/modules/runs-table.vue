<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SearchRun } from '@/types/outreach';
import { money, runMethod, runTones, seedNames } from '../search-display';

/** 后端只给最近 50 次，不分页 */
const props = defineProps<{ runs: SearchRun[]; loading: boolean; busy: string }>();
const emit = defineEmits<{ open: [id: string]; download: [run: SearchRun] }>();

type ActionKey = 'open' | 'download';

function actions(run: SearchRun): Array<RowAction<ActionKey>> {
  const disabled = run.status !== 'DONE';
  const title = disabled ? '搜索完成后才有结果' : undefined;
  return [
    { key: 'open', label: '查看', disabled, title },
    { key: 'download', label: '下载', disabled: disabled || props.busy === `download-${run.id}`, title }
  ];
}

function runAction(key: ActionKey, run: SearchRun) {
  if (key === 'open') emit('open', run.id);
  else emit('download', run);
}

const countCells = [
  { key: 'found', label: '找到' },
  { key: 'CREATED', label: '入库' },
  { key: 'DUPLICATE', label: '已有' },
  { key: 'EXCLUDED', label: '排除' },
  { key: 'UNSOURCED', label: '无来源' },
  { key: 'contacts', label: '邮箱' }
] as const;
</script>

<template>
  <div class="min-h-0 flex-1">
    <ElTable v-loading="loading" :data="runs" row-key="id" height="100%" empty-text="还没有搜索过">
      <ElTableColumn label="时间" width="136" fixed="left">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="方式" width="74">
        <template #default="{ row }">{{ runMethod(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="方向" width="90">
        <template #default="{ row }">{{ row.direction_label || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="市场" width="50" prop="market" />
      <ElTableColumn label="品类 / 参考公司" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ (row.kind === 'LOOKALIKE' ? seedNames(row) : row.product) || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="买家类型" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.buyer_type || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <ElTooltip :content="row.error" :disabled="!row.error" placement="top">
            <StatusTag :tone="runTones[row.status as SearchRun['status']]" :label="row.status_label" />
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn
        v-for="cell in countCells"
        :key="cell.key"
        :label="cell.label"
        :width="cell.label.length > 2 ? 60 : 46"
        align="right"
      >
        <template #default="{ row }">{{ row.counts[cell.key] ?? '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="搜索次数" width="74" align="right" prop="search_calls" />
      <ElTableColumn label="花费" width="62" align="right">
        <template #default="{ row }">{{ money(row.cost_usd) }}</template>
      </ElTableColumn>
      <ElTableColumn label="发起人" width="70" show-overflow-tooltip>
        <template #default="{ row }">{{ row.requested_by_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="124" fixed="right" align="center">
        <template #default="{ row }">
          <RowActions label="搜索结果操作" :actions="actions(row)" @select="runAction($event, row)" />
        </template>
      </ElTableColumn>
    </ElTable>
  </div>
</template>

<style scoped lang="scss">
.el-table {
  :deep(.cell) {
    padding: 0 8px;
  }

  :deep(.el-table__body td.el-table__cell) {
    height: 48px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 20px;
  }
}
</style>
