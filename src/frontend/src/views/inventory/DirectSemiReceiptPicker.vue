<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchDirectReceiptOptions } from '@/api/internalReceipts'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import type { DirectReceiptChoice, DirectReceiptTask, MetalReceiptSource } from '@/types/internalReceipt'
import { receiptCategoryLabels } from '@/utils/internalReceipt'
import { metalReceiptPendingKey } from '@/utils/metalReceipt'

const visible = defineModel<boolean>({ required: true })
const router = useRouter()
const tasks = ref<DirectReceiptTask[]>([])
const task = ref<DirectReceiptTask>()
const loading = ref(false)
const error = ref('')
let sequence = 0
let pendingKey = ''
const owned = useIdentityOwnedStorage({ storage: 'session', key: uid => `${pendingKey}:user:${uid}` })

async function search(keyword: string) {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    const result = await fetchDirectReceiptOptions({ search: keyword.trim() })
    if (current === sequence) tasks.value = result
  } catch {
    if (current === sequence) {
      tasks.value = []
      error.value = '生产任务单加载失败，请重新查询。'
    }
  } finally {
    if (current === sequence) loading.value = false
  }
}
function chooseTask(id: string) {
  task.value = tasks.value.find(item => item.id === id)
}
function metalSource(taskId: string, choice: DirectReceiptChoice): MetalReceiptSource {
  const whole = { production_task_id: taskId }
  const plans = choice.products.map(row => ({ schedule_product_id: row.id }))
  // 金工款色增减后仍先回到原来的待核对请求。
  for (const source of [whole, ...plans]) {
    pendingKey = metalReceiptPendingKey(source, true)
    if (owned.read() !== null) return source
  }
  return plans.length === 1 ? plans[0]! : whole
}
function open(choice: DirectReceiptChoice) {
  if (!task.value || !choice.products.length) return
  try {
    owned.assertCurrent()
    const source = choice.plan_category === 'METAL'
      ? metalSource(task.value.id, choice) : { schedule_id: choice.schedule_id }
    visible.value = false
    void router.push({ name: 'direct-semi-receipt', query: { ...source, plan_category: choice.plan_category } })
  } catch {
    error.value = '无法核对当前身份或待入库记录，请重新打开本页。'
  }
}
onMounted(() => search(''))
</script>

<template>
  <AppWindowDialog v-model="visible" title="直接入库" :width="660" :minimizable="false">
    <ElForm label-width="112px" label-position="left">
      <ElFormItem label="生产任务单号" required>
        <ElSelect :model-value="task?.id" filterable remote clearable :loading="loading" :remote-method="search"
          aria-label="生产任务单号" placeholder="搜索生产任务单号" no-data-text="暂无可入库任务" @change="chooseTask">
          <ElOption v-for="row in tasks" :key="row.id" :value="row.id" :label="row.task_number" />
        </ElSelect>
      </ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false"><ElButton link type="primary" @click="search('')">重试</ElButton></ElAlert>
      <ElFormItem v-if="task" label="入库作业" required>
        <ElButton v-for="choice in task.choices" :key="choice.plan_category" type="primary" plain
          :disabled="loading || !choice.products.length" @click="open(choice)">{{ receiptCategoryLabels[choice.plan_category] }}</ElButton>
        <span v-if="!task.choices.length">该任务暂无可入库的厂内作业。</span>
      </ElFormItem>
    </ElForm>
    <template #footer><ElButton @click="visible = false">取消</ElButton></template>
  </AppWindowDialog>
</template>
