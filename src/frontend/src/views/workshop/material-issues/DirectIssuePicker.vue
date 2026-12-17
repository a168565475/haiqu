<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchDirectIssueTasks, fetchMaterialIssues } from '@/api/materialIssues'
import type { DirectIssueChoice, DirectIssueTask, MaterialIssue } from '@/types/materialIssue'

const visible = defineModel<boolean>({ required: true })
const router = useRouter()
const labels = { METAL: '金工', CUTTING: '裁剪', SEWING: '车缝', ASSEMBLY: '装配' }
const tasks = ref<DirectIssueTask[]>([])
const task = ref<DirectIssueTask>()
const pending = ref<MaterialIssue[]>([])
const loading = ref(false)
const checking = ref(false)
const error = ref('')
const checkError = ref('')
let sequence = 0

async function search(keyword: string) {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    const data = await fetchDirectIssueTasks(keyword.trim())
    if (current === sequence) tasks.value = data
  } catch {
    if (current === sequence) {
      tasks.value = []
      error.value = '生产任务单加载失败，请重新查询。'
    }
  } finally {
    if (current === sequence) loading.value = false
  }
}
async function chooseTask(id: string) {
  const selected = tasks.value.find(item => item.id === id)
  task.value = selected
  pending.value = []
  checkError.value = ''
  if (!selected) return
  checking.value = true
  try {
    const result = await fetchMaterialIssues({ production_task_id: id, status: 'PENDING_REVIEW', page_size: 100 })
    if (task.value?.id === id) pending.value = result.data
  } catch {
    if (task.value?.id === id) checkError.value = '待审核领料单查询失败，请先核对是否已经申请。'
  } finally {
    if (task.value?.id === id) checking.value = false
  }
}
function open(choice: DirectIssueChoice) {
  if (!task.value) return
  visible.value = false
  void router.push({ name: 'material-issue-direct-new', query: {
    production_task_id: task.value.id, workshop_id: choice.workshop_id,
    plan_category: choice.plan_category, issue_scope: choice.issue_scope,
    product_line_id: choice.product_line_id, schedule_product_id: choice.schedule_product_id,
  } })
}
function showPending(row: MaterialIssue) {
  visible.value = false
  void router.push({ name: 'material-issue-detail', params: { issueId: row.id } })
}
onMounted(() => search(''))
</script>

<template>
  <AppWindowDialog v-model="visible" title="直接领料" :width="620" :minimizable="false">
    <ElForm label-width="112px" label-position="left">
      <ElFormItem label="生产任务单号" required>
        <ElSelect :model-value="task?.id" filterable remote clearable :loading="loading" :remote-method="search"
          aria-label="生产任务单号" placeholder="搜索生产任务单号" no-data-text="暂无可领料任务" @change="chooseTask">
          <ElOption v-for="row in tasks" :key="row.id" :value="row.id" :label="row.task_number" />
        </ElSelect>
      </ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false"><ElButton link type="primary" @click="search('')">重试</ElButton></ElAlert>
      <ElFormItem v-if="task" label="领料作业" required>
        <ElButton v-for="choice in task.choices" :key="choice.issue_scope" type="primary" plain
          :disabled="checking" @click="open(choice)">{{ labels[choice.plan_category] }}</ElButton>
      </ElFormItem>
    </ElForm>
    <ElAlert v-if="checkError" :title="checkError" type="warning" :closable="false" />
    <ElTable v-if="pending.length" :data="pending" border max-height="210">
      <ElTableColumn label="本任务待审核领料单" prop="issue_number" min-width="168" />
      <ElTableColumn label="车间" prop="workshop.name" />
      <ElTableColumn label="领料人" prop="recipient.name" />
      <ElTableColumn label="操作" width="98"><template #default="{ row }">
        <ElButton type="primary" link @click="showPending(row)">查看原单</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <template #footer><ElButton @click="visible = false">取消</ElButton></template>
  </AppWindowDialog>
</template>
