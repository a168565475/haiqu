<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDate, formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { ScheduleProductExecution } from '@/types/scheduleExecution';
import { statusTone } from '../execution-text';

const props = defineProps<{
  issues: ScheduleProductExecution['material_issues'];
  productionTaskId: string;
  productLineId: string;
}>();
const router = useRouter();
const auth = useAuthStore();
/** 跟单只能看单张领料单，不能进领料列表 */
const canOpenMaterialIssues = computed(() => canOpenPage('material-issues', auth));

function openMaterialIssues() {
  router.push({
    name: 'material-issues',
    query: { production_task_id: props.productionTaskId, product_line_id: props.productLineId }
  });
}
</script>

<template>
  <PagePanel title="本产品领料记录" note="按当前生产任务及产品关联" flush data-testid="material-issues">
    <template v-if="issues.allowed && canOpenMaterialIssues" #actions>
      <ElButton link type="primary" data-all-issues @click="openMaterialIssues">查看全部</ElButton>
    </template>
    <p v-if="!issues.allowed" class="p-16px text-secondary">当前账号没有查看本产品领料记录的权限。</p>
    <ElTable v-else :data="issues.records" row-key="id" class="material-issues">
      <ElTableColumn prop="issue_number" label="领料单号" min-width="160" />
      <ElTableColumn label="领料车间" min-width="120">
        <template #default="{ row }">{{ row.workshop_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="领料人" min-width="96">
        <template #default="{ row }">{{ row.recipient_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="材料项数" min-width="80" align="right">
        <template #default="{ row }">{{ row.line_count }} 项</template>
      </ElTableColumn>
      <ElTableColumn label="申请领料日期" min-width="112">
        <template #default="{ row }">{{ formatDate(row.issue_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="实际出库时间" min-width="140">
        <template #default="{ row }">{{ formatDateTime(row.issued_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" min-width="96">
        <template #default="{ row }">
          <StatusTag :label="row.status_display" :tone="statusTone(row.status)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="64" fixed="right" align="center">
        <template #default="{ row }">
          <ElButton
            link
            type="primary"
            :aria-label="`查看领料单${row.issue_number}`"
            @click="router.push({ name: 'material-issue-detail', params: { issueId: row.id } })"
          >
            查看
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>当前生产任务及产品暂无关联领料记录。</template>
    </ElTable>
    <p v-if="issues.allowed && issues.records.length" class="px-16px py-8px text-12px text-secondary">
      材料数量在明细中按各自单位展示，不混合汇总。
    </p>
  </PagePanel>
</template>

<style scoped lang="scss">
@use './table';

.material-issues {
  @include table.compact;
}
</style>
