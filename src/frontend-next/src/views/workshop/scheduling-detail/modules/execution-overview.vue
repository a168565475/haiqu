<script setup lang="ts">
import type { ScheduleProductExecution } from '@/types/scheduleExecution';
import InternalPlans from './internal-plans.vue';
import MaterialIssues from './material-issues.vue';
import OutsourcingOrders from './outsourcing-orders.vue';

/** 当前产品的作业计划、外发单和领料记录 */
defineProps<{
  scheduleId: string;
  productionTaskId: string;
  productLineId: string;
  summary: ScheduleProductExecution | null;
  loading: boolean;
  failed: boolean;
  active: boolean;
}>();
</script>

<template>
  <p
    v-if="loading || failed || !summary"
    class="border-1 border-line rounded-8px border-solid bg-surface p-16px text-secondary"
    role="status"
  >
    {{ loading ? '正在加载内部作业、外发和领料信息…' : '关联信息未能加载，请使用上方“重试关联信息”。' }}
  </p>
  <template v-else>
    <InternalPlans
      :schedule-id="scheduleId"
      :production-task-id="productionTaskId"
      :product-line-id="productLineId"
      :summary="summary"
      :active="active"
    />
    <OutsourcingOrders :outsourcing="summary.outsourcing" />
    <MaterialIssues
      :issues="summary.material_issues"
      :production-task-id="productionTaskId"
      :product-line-id="productLineId"
    />
  </template>
</template>
