<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, Calendar, Document, Tools } from '@element-plus/icons-vue'
import type { DirectorJob, DirectorWorkshop } from '@/types/workshopDirectorWorkbench'
import { amount, countdown, deadlineLabel, dueTone, orderAmounts, shortDate } from './WorkshopDirectorDisplay'

const props = defineProps<{ job: DirectorJob; workshop: DirectorWorkshop; today: string }>()
const isAssembly = computed(() => props.workshop === 'ASSEMBLY')
</script>

<template>
  <button type="button" class="glass job-card">
    <span class="card-head"><strong class="task-code"><Document />{{ job.task_number }}</strong><span class="jump">查看明细 <ArrowRight /></span></span>
    <strong class="product">{{ job.product_name }}<template v-if="job.craft_name"> · {{ job.craft_name }}</template> · {{ orderAmounts(job) }}</strong>
    <span class="workstep"><Tools /><span>{{ job.latest_date ? (job.latest_date === today ? '今日报工' : '最近报工 ' + shortDate(job.latest_date)) : '最近工序' }} · {{ job.latest_operation || job.craft_name || '暂无记录' }}</span></span>
    <span class="deadline"><span><small>{{ deadlineLabel[workshop] }}</small><strong><Calendar />{{ job.due_date }}</strong></span><b :class="dueTone(job.days_remaining)">{{ countdown(job.days_remaining) }}</b></span>
    <template v-if="job.progress_percent !== null">
      <span class="meter-head"><span>完成进度</span><strong>{{ job.progress_percent }}%</strong></span>
      <span class="meter" aria-hidden="true"><i :style="{ width: job.progress_percent + '%' }" /></span>
    </template>
    <span v-if="job.quantity.done !== null && job.quantity.remaining !== null" class="counts">
      <span>{{ isAssembly ? '累计成品入库' : '该工序已报' }} <b>{{ amount(job.quantity.done, job.quantity.unit) }}</b></span>
      <span>{{ isAssembly ? '还差入库' : '该工序还差' }} <b>{{ amount(job.quantity.remaining, job.quantity.unit) }}</b></span>
    </span>
    <template v-else>
      <span v-if="job.quantity.done !== null" class="meter-head"><span>{{ isAssembly ? '累计成品入库' : '该工序已报' }}</span><strong>{{ amount(job.quantity.done, job.quantity.unit) }}</strong></span>
      <span class="quantity-note">{{ job.quantity.reason || '暂无可核算的进度数量' }}</span>
    </template>
  </button>
</template>
