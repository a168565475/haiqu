<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { DirectorSelection, DirectorWorkshop } from '@/types/workshopDirectorWorkbench';
import { countdown, deadlineLabel, orderAmounts, stageLabel } from '@/views/workbench/WorkshopDirectorDisplay';
import SectionState from '../../components/section-state.vue';
import { dueClass } from '../due-class';
import { useDetails } from '../use-details';
import JobDetail from './job-detail.vue';
import RecordTable from './record-table.vue';

const props = defineProps<{ workshop: DirectorWorkshop; selection: DirectorSelection }>();
const emit = defineEmits<{ close: [] }>();
const { page, selectedJob, jobs, records, detail, error, title, meta, retry } = useDetails(props);
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="title"
    :width="960"
    :min-width="300"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <ElButton v-if="selectedJob" class="back mb-8px" link type="primary" @click="selectedJob = null">
      ‹ 返回{{ selection.kind === 'records' ? '记录' : '排程' }}列表
    </ElButton>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <JobDetail v-else-if="detail" :detail="detail" :workshop="workshop" />
    <template v-else-if="jobs">
      <SectionState v-if="!jobs.data.length" text="当前没有符合条件的作业计划。" />
      <ElTable v-else :data="jobs.data" row-key="id" max-height="520">
        <ElTableColumn label="生产任务单号" min-width="130">
          <template #default="{ row }">
            <ElButton link type="primary" @click="selectedJob = row.id">{{ row.task_number }}</ElButton>
          </template>
        </ElTableColumn>
        <ElTableColumn label="产品" min-width="150">
          <template #default="{ row }">
            {{ row.product_name }}
            <small v-if="row.craft_name" class="block text-12px text-secondary">{{ row.craft_name }}</small>
          </template>
        </ElTableColumn>
        <ElTableColumn label="订单数量" min-width="100" align="right">
          <template #default="{ row }">{{ orderAmounts(row) || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn prop="due_date" :label="deadlineLabel[workshop]" width="124" />
        <ElTableColumn label="离排产期限" width="104">
          <template #default="{ row }">
            <template v-if="row.stage === 'completed'">—</template>
            <span v-else :class="dueClass(row.days_remaining)">{{ countdown(row.days_remaining) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="进度" min-width="110">
          <template #default="{ row }">
            {{ stageLabel[row.stage as keyof typeof stageLabel] }}
            <template v-if="row.progress_percent !== null">{{ row.progress_percent }}%</template>
          </template>
        </ElTableColumn>
      </ElTable>
    </template>
    <template v-else-if="records">
      <SectionState v-if="!records.data.available" text="当前账号没有查看记录的权限。" />
      <SectionState v-else-if="!records.data.records.length" text="本期没有记录。" />
      <RecordTable v-else :records="records.data.records" drill @open="selectedJob = $event" />
    </template>
    <SectionState v-else loading text="正在加载明细…" />
    <footer
      v-if="meta && (jobs || records?.data.available)"
      class="mt-12px flex flex-wrap items-center justify-between gap-12px text-secondary"
    >
      <span>共 {{ meta.total }} {{ jobs ? '项作业计划' : '条明细' }}</span>
      <ElPagination
        v-if="meta.total_pages > 1"
        v-model:current-page="page"
        :total="meta.total"
        :page-size="meta.page_size"
        layout="prev, pager, next"
      />
    </footer>
  </AppWindowDialog>
</template>
