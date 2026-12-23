<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import { formatWageMoney } from '@/utils/wageMoney';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { injectWageForm } from '../use-wage-form';
import { historyOperationCount } from '../wage-line';

const { historyVisible, historyLoading, historyRows, useHistory } = injectWageForm();
</script>

<template>
  <AppWindowDialog v-model="historyVisible" title="引用历史批准工价" :width="1200" :height="680" destroy-on-close>
    <ElTable v-loading="historyLoading" :data="historyRows" height="540" data-testid="history-table">
      <ElTableColumn
        prop="production_task.task_number"
        label="生产任务单号"
        min-width="130"
        fixed="left"
        show-overflow-tooltip
      />
      <ElTableColumn prop="product.name" label="产品" min-width="160" show-overflow-tooltip />
      <ElTableColumn label="产品编码" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.product.code || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="货号" min-width="110" show-overflow-tooltip>
        <template #default="{ row }">{{ row.product.number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ row.product.specification || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="创建时间" width="148">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="工价合计" width="96" align="right">
        <template #default="{ row }">{{ formatWageMoney(row.declared_total) }}</template>
      </ElTableColumn>
      <ElTableColumn label="工序数" width="76">
        <template #default="{ row }">{{ historyOperationCount(row.lines) }} 道</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="72" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" @click="useHistory(row)">引用</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>{{ historyLoading ? ' ' : '暂无可见的批准历史方案' }}</template>
    </ElTable>
  </AppWindowDialog>
</template>
