<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { internalReceiptTitle } from '@/utils/internalReceipt';
import ColorReceipt from './modules/color-receipt.vue';
import MetalReceipt from './modules/metal-receipt.vue';
import ScheduledReceipt from './modules/scheduled-receipt.vue';
import { sourceCategoryLabel, validReceiptSource } from './receipt-source';

const route = useRoute();
const warehouseDirect = route.name === 'direct-semi-receipt';
const validSource = computed(() => validReceiptSource(route.query, warehouseDirect));
const sourceError = computed(() => {
  if (warehouseDirect) return '入库来源参数无效，请从车间入库重新选择生产任务单和入库作业。';
  const { plan_category } = route.query;
  return `入库来源参数无效，请从${sourceCategoryLabel(plan_category)}作业计划的产品行进入${internalReceiptTitle(plan_category)}。`;
});
const metalKey = computed(() => {
  const { production_task_id, schedule_product_id } = route.query;
  return production_task_id ? `task:${production_task_id}` : String(schedule_product_id);
});
</script>

<template>
  <ElAlert v-if="!validSource" :title="sourceError" type="error" :closable="false" show-icon />
  <MetalReceipt v-else-if="route.query.plan_category === 'METAL'" :key="metalKey" :warehouse-direct="warehouseDirect" />
  <ScheduledReceipt
    v-else-if="route.query.schedule_id"
    :key="`${route.query.plan_category}:${route.query.schedule_id}`"
    :warehouse-direct="warehouseDirect"
    :schedule-id="String(route.query.schedule_id)"
    :category="route.query.plan_category === 'CUTTING' ? 'CUTTING' : 'SEWING'"
  />
  <ColorReceipt v-else :key="`${route.query.plan_category}:${route.query.schedule_product_id}`" />
</template>
