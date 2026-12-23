<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import PagePanel from '@/components/page/page-panel.vue';
import { useAccessContext } from '../access-context';
import { auditNames } from '../access-text';

const { text, dialogs, logs, auditPage, auditPages, changeAuditPage } = useAccessContext();
</script>

<template>
  <PagePanel title="授权变更记录" note="记录变更前后内容与操作者，只读，不记录密码" class="history-panel" flush>
    <ElTable :data="logs" row-key="id" height="100%" empty-text="暂无授权变更记录">
      <ElTableColumn label="时间" width="170">
        <template #default="{ row }">{{ formatDateTime(row.occurred_at) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="actor_name_snapshot" label="操作者" width="150" />
      <ElTableColumn label="操作" width="180">
        <template #default="{ row }">{{ auditNames[row.action] || '授权变更' }}</template>
      </ElTableColumn>
      <ElTableColumn label="对象" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ text.auditTarget(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="详情" width="110" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" type="primary" plain @click="dialogs.showAudit(row)">查看详情</ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
    <footer class="flex justify-end px-16px py-10px">
      <ElPagination
        :current-page="auditPage"
        :page-count="auditPages"
        layout="prev, pager, next"
        @update:current-page="changeAuditPage"
      />
    </footer>
  </PagePanel>
</template>

<style scoped lang="scss">
.history-panel {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;

  :deep(> div:last-child) {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
  }
}
</style>
