<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { AxiosError, isCancel } from 'axios'
import { fetchScheduleItems } from '@/api/productionScheduling'
import { fetchDirectReceiptOptions } from '@/api/internalReceipts'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import type { ReceiptProduct } from '@/types/internalReceipt'
import { receiptPendingKey } from '@/utils/internalReceipt'
import InternalSemiReceiptView from './InternalSemiReceiptView.vue'

const props = defineProps<{ scheduleId: string; category: 'CUTTING' | 'SEWING'; warehouseDirect?: boolean }>()
const choices = ref<ReceiptProduct[]>([])
const selected = ref('')
const loading = ref(false)
const error = ref('')
let pendingKey = ''
const owned = useIdentityOwnedStorage({ storage: 'session', key: uid => `${pendingKey}:user:${uid}` })

async function load() {
  loading.value = true
  error.value = ''
  try {
    const products = props.warehouseDirect
      ? (await fetchDirectReceiptOptions({ schedule_id: props.scheduleId })).flatMap(task => task.choices)
        .filter(choice => choice.plan_category === props.category && choice.schedule_id === props.scheduleId)
        .flatMap(choice => choice.products)
      : (await fetchScheduleItems({ category: props.category, schedule_id: props.scheduleId, page_by: 'task' })).data
    owned.assertCurrent()
    const pending: string[] = []
    choices.value = products.filter(row => {
      if (row.schedule_id !== props.scheduleId) return false
      pendingKey = receiptPendingKey(row.id, props.category, props.warehouseDirect)
      if (owned.read() !== null) {
        pending.push(row.id)
        return true
      }
      return (props.warehouseDirect || ('production_task_status' in row && row.production_task_status === 'IN_PRODUCTION'))
        && (props.category !== 'SEWING' || row.planned_quantity > 0)
    })
    if (!choices.value.length) error.value = props.warehouseDirect ? '没有可入库的款色，请返回车间入库核对。' : '没有可入库的款色，请返回作业计划核对。'
    // 未确认的申请仍按原排产产品核对，普通多色单由员工按实物选择。
    selected.value = pending.length ? pending[0]! : choices.value.length === 1 ? choices.value[0]!.id : ''
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return
    error.value = cause instanceof AxiosError && cause.response?.data?.error?.message || '无法读取入库款色或待核对记录，请重试。'
  } finally {
    if (owned.isCurrent()) loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <ElSkeleton v-if="loading" :rows="6" animated />
  <ElResult v-else-if="error" icon="warning" :title="error">
    <template #extra><ElButton @click="load">重新加载</ElButton></template>
  </ElResult>
  <!-- 选片、手改数量和预览版本按排产产品暂存，整批共用一次交仓日期。 -->
  <InternalSemiReceiptView v-else-if="choices.length" :choices="choices"
    :source-id="selected" :category="category" :warehouse-direct="warehouseDirect" />
</template>
