<script setup lang="ts">
import { computed } from 'vue'
import { ElAlert } from 'element-plus'
import { useRoute } from 'vue-router'
import { internalReceiptTitle } from '@/utils/internalReceipt'
import InternalSemiReceiptView from './InternalSemiReceiptView.vue'
import MetalInternalReceiptView from './MetalInternalReceiptView.vue'
import ScheduledSemiReceiptView from './ScheduledSemiReceiptView.vue'

const route = useRoute()
const warehouseDirect = route.name === 'direct-semi-receipt'
const sourceId = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const validSource = computed(() => {
  const { plan_category, production_task_id, schedule_product_id, schedule_id } = route.query
  if (schedule_id !== undefined) return (plan_category === 'CUTTING' || plan_category === 'SEWING')
    && production_task_id === undefined && schedule_product_id === undefined
    && typeof schedule_id === 'string' && sourceId.test(schedule_id)
  if (production_task_id !== undefined) return plan_category === 'METAL' && schedule_product_id === undefined
    && typeof production_task_id === 'string' && sourceId.test(production_task_id)
  if (warehouseDirect && plan_category !== 'METAL') return false
  return typeof schedule_product_id === 'string' && sourceId.test(schedule_product_id)
    && (plan_category === 'METAL' || plan_category === 'CUTTING' || plan_category === 'SEWING')
})
const sourceError = computed(() => {
  if (warehouseDirect) return '入库来源参数无效，请从车间入库重新选择生产任务单和入库作业。'
  const category = route.query.plan_category === 'METAL' ? '金工' : route.query.plan_category === 'SEWING' ? '车缝' : route.query.plan_category === 'CUTTING' ? '裁剪' : '金工、裁剪或车缝'
  return `入库来源参数无效，请从${category}作业计划的产品行进入${internalReceiptTitle(route.query.plan_category)}。`
})
</script>

<template>
  <section v-if="!validSource" class="semi-receipt-source-error">
    <ElAlert :title="sourceError" type="error" :closable="false" show-icon />
  </section>
  <MetalInternalReceiptView v-else-if="route.query.plan_category === 'METAL'" :key="route.query.production_task_id ? `task:${route.query.production_task_id}` : String(route.query.schedule_product_id)" :warehouse-direct="warehouseDirect" />
  <ScheduledSemiReceiptView v-else-if="route.query.schedule_id" :key="`${route.query.plan_category}:${route.query.schedule_id}`"
    :warehouse-direct="warehouseDirect" :schedule-id="String(route.query.schedule_id)" :category="route.query.plan_category === 'CUTTING' ? 'CUTTING' : 'SEWING'" />
  <InternalSemiReceiptView v-else :key="`${route.query.plan_category}:${route.query.schedule_product_id}`" />
</template>
