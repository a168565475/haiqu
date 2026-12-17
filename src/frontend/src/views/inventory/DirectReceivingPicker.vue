<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchDirectReceivingTasks } from '@/api/inventory'
import type { DirectReceivingTask, WarehouseMaterialSection } from '@/types/inventory'

const visible = defineModel<boolean>({ required: true })
const router = useRouter()
const tasks = ref<DirectReceivingTask[]>([])
const task = ref<DirectReceivingTask>()
const loading = ref(false)
const error = ref('')
let request = 0

async function search(keyword: string) {
  const current = ++request
  loading.value = true
  error.value = ''
  try {
    const result = await fetchDirectReceivingTasks(keyword.trim())
    if (current === request) tasks.value = result
  } catch {
    if (current === request) {
      tasks.value = []
      error.value = '生产任务单加载失败，请重新查询。'
    }
  } finally {
    if (current === request) loading.value = false
  }
}
function chooseTask(id: string) {
  task.value = tasks.value.find(item => item.id === id)
}
function open(section: WarehouseMaterialSection) {
  if (!task.value) return
  visible.value = false
  void router.push({
    name: 'material-purchase-direct-inbound', params: { taskId: task.value.id },
    query: { material_section: section },
  })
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
      <ElFormItem v-if="task" label="材料分区" required>
        <ElSpace wrap>
          <ElButton v-for="section in task.receiving_sections" :key="section.id" type="primary" plain
            @click="open(section.id)">{{ section.name }}</ElButton>
        </ElSpace>
        <span v-if="!task.receiving_sections.length">该任务暂无可入库材料。</span>
      </ElFormItem>
    </ElForm>
    <template #footer><ElButton @click="visible = false">取消</ElButton></template>
  </AppWindowDialog>
</template>
