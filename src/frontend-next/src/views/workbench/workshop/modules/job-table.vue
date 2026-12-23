<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { DirectorJob, DirectorOverview } from '@/types/workshopDirectorWorkbench';
import { amount, countdown, deadlineLabel, orderAmounts, shortDate } from '@/views/workbench/WorkshopDirectorDisplay';
import SectionState from '../../components/section-state.vue';
import { dueClass } from '../due-class';

/** 期限最近的几项在制计划，点一行看工序和报工记录 */
const props = defineProps<{ overview: DirectorOverview }>();
const emit = defineEmits<{ open: [id: string]; rule: [] }>();
const assembly = computed(() => props.overview.workshop === 'ASSEMBLY');
const doneLabel = computed(() => (assembly.value ? '累计成品入库' : '该工序已报'));
const remainingLabel = computed(() => (assembly.value ? '还差入库' : '该工序还差'));

function stepLabel(job: DirectorJob) {
  if (!job.latest_date) return '最近工序';
  return job.latest_date === props.overview.as_of ? '今日报工' : `最近报工 ${shortDate(job.latest_date)}`;
}
</script>

<template>
  <PagePanel title="当前在制" flush>
    <template #actions>
      <ElButton link type="primary" title="查看在制和期限口径" @click="emit('rule')">按排产期限排序，查看口径</ElButton>
    </template>
    <ElTable
      v-if="overview.jobs.length"
      :data="overview.jobs"
      row-key="id"
      row-class-name="job-row"
      @row-click="job => emit('open', job.id)"
    >
      <ElTableColumn label="生产任务单号" min-width="124">
        <template #default="{ row }">
          <ElButton link type="primary" @click.stop="emit('open', row.id)">{{ row.task_number }}</ElButton>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="140">
        <template #default="{ row }">
          {{ row.product_name }}
          <small v-if="row.craft_name" class="block text-12px text-secondary">{{ row.craft_name }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="订单数量" min-width="96" align="right">
        <template #default="{ row }">{{ orderAmounts(row) || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="最近工序" min-width="112">
        <template #default="{ row }">
          {{ row.latest_operation || row.craft_name || '暂无记录' }}
          <small class="block text-12px text-secondary">{{ stepLabel(row) }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="deadlineLabel[overview.workshop]" width="124">
        <template #default="{ row }">
          <b class="countdown font-600" :class="dueClass(row.days_remaining)">{{ countdown(row.days_remaining) }}</b>
          <small class="block text-12px text-secondary">{{ row.due_date }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="完成进度" width="112">
        <template #default="{ row }">
          <template v-if="row.progress_percent !== null">
            <span class="progress">{{ row.progress_percent }}%</span>
            <span class="meter" aria-hidden="true"><i :style="{ width: `${row.progress_percent}%` }"></i></span>
          </template>
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="`${doneLabel} / ${remainingLabel}`" min-width="150">
        <template #default="{ row }">
          <span v-if="row.quantity.done !== null" class="done block">
            {{ doneLabel }} {{ amount(row.quantity.done, row.quantity.unit) }}
          </span>
          <span v-if="row.quantity.done !== null && row.quantity.remaining !== null" class="remaining font-500">
            {{ remainingLabel }} {{ amount(row.quantity.remaining, row.quantity.unit) }}
          </span>
          <small v-else class="quantity-note text-12px text-secondary">
            {{ row.quantity.reason || '暂无可核算的进度数量' }}
          </small>
        </template>
      </ElTableColumn>
    </ElTable>
    <SectionState
      v-else
      class="empty-jobs"
      :text="overview.counts.working === null ? '当前账号无法查看本车间的在制进度。' : '当前没有在制的作业计划。'"
    />
  </PagePanel>
</template>

<style scoped lang="scss">
:deep(.job-row) {
  cursor: pointer;
}

.meter {
  display: block;
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--erp-color-neutral-hover);

  i {
    display: block;
    height: 100%;
    background: var(--erp-color-brand);
  }
}
</style>
