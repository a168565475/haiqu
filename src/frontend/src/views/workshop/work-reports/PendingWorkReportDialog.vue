<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { confirmPendingWorkReport, fetchPendingWorkReportCount, fetchPendingWorkReports } from '@/api/workshopReporting'
import type { PendingWorkReport } from '@/types/workshopReporting'

const emit = defineEmits<{ confirmed: [] }>()
const open = ref(false)
const count = ref<number | null>(null)
const countError = ref(false)
const rows = ref<PendingWorkReport[]>([])
const totalRows = ref(0)
const page = ref(1)
const pageSize = 20
const dateFormatter = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
const today = ref(dateFormatter.format(new Date()))
const selectedDate = ref('')
const status = ref<PendingWorkReport['status']>('PENDING')
const loading = ref(false)
const confirming = ref('')
const loadError = ref('')
let request = 0
let interval: ReturnType<typeof setInterval>

function errorBody(error: unknown) {
  return (error as { response?: { data?: { error?: { message?: string; field_errors?: Record<string, unknown> } } } })
    ?.response?.data?.error
}

async function refreshTodayCount(current: number) {
  try {
    const total = await fetchPendingWorkReportCount()
    if (current !== request) return
    count.value = total
    countError.value = false
  } catch {
    if (current !== request) return
    count.value = null
    countError.value = true
  }
}

async function refresh() {
  const current = ++request
  today.value = dateFormatter.format(new Date())
  const showingTodayPending = !selectedDate.value && status.value === 'PENDING'
  loading.value = true
  loadError.value = ''
  try {
    if (!open.value) {
      await refreshTodayCount(current)
    } else {
      if (!showingTodayPending) void refreshTodayCount(current)
      const result = await fetchPendingWorkReports(page.value, pageSize, selectedDate.value || undefined, status.value)
      if (current !== request) return
      totalRows.value = result.meta.total
      if (showingTodayPending) {
        count.value = result.meta.total
        countError.value = false
      }
      const lastPage = Math.max(1, Math.ceil(result.meta.total / pageSize))
      if (page.value > lastPage) {
        page.value = lastPage
        await refresh()
        return
      }
      rows.value = result.data
    }
  } catch (error) {
    if (current !== request) return
    if (page.value > 1 && (error as { response?: { status?: number } }).response?.status === 404) {
      page.value = 1
      await refresh()
      return
    }
    rows.value = []
    totalRows.value = 0
    if (showingTodayPending) {
      count.value = null
      countError.value = true
    }
    loadError.value = errorBody(error)?.message || '待提交报工读取失败，请刷新重试。'
  } finally {
    if (current === request) loading.value = false
  }
}

function openPending() {
  open.value = true
  selectedDate.value = ''
  status.value = 'PENDING'
  page.value = 1
  rows.value = []
  void refresh()
}

function selectDate(value: string) {
  selectedDate.value = value === today.value ? '' : value
  resetPage()
}
function resetPage() {
  page.value = 1
  rows.value = []
  void refresh()
}

async function confirm(row: PendingWorkReport) {
  if (confirming.value) return
  confirming.value = row.id
  try {
    try {
      await confirmPendingWorkReport(row)
    } catch (error) {
      if (!errorBody(error)?.field_errors?.confirm_plan_completion) throw error
      await ElMessageBox.confirm('本次报工后所有工序均已完成，确认完成该生产计划吗？', '确认完成生产计划', {
        type: 'warning', confirmButtonText: '确认完成并提交', cancelButtonText: '取消',
      })
      await confirmPendingWorkReport(row, true)
    }
    ElMessage.success(row.quantity === 0 ? '零产量已核实。' : '报工已提交。')
    if (row.quantity > 0) emit('confirmed')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorBody(error)?.message || '提交结果未确认，请刷新核对。')
  } finally {
    confirming.value = ''
    await refresh()
  }
}

function refreshVisible() {
  if (document.visibilityState === 'visible' && !confirming.value && !loading.value) void refresh()
}

onMounted(() => {
  void refresh()
  document.addEventListener('visibilitychange', refreshVisible)
  interval = setInterval(refreshVisible, 60000)
})
onBeforeUnmount(() => {
  request++
  clearInterval(interval)
  document.removeEventListener('visibilitychange', refreshVisible)
})
</script>

<template>
  <ElButton class="erp-button-motion wr-pending-entry" aria-haspopup="dialog" @click="openPending">
    今日待提交<ElBadge v-if="count" :value="String(count)" :aria-label="`${count} 条未核实`" />
  </ElButton>
  <AppWindowDialog v-model="open" title="今日待提交" :width="1140" destroy-on-close :minimizable="false">
  <section class="wr-pending-list" aria-label="待核实的报工">
    <header class="wr-pending-toolbar">
      <ElDatePicker :model-value="selectedDate || today" type="date" value-format="YYYY-MM-DD" :clearable="false"
        aria-label="报工日期" @update:model-value="selectDate" />
      <ElRadioGroup v-model="status" aria-label="提交状态" @change="resetPage">
        <ElRadioButton value="PENDING">待提交</ElRadioButton>
        <ElRadioButton value="CONFIRMED">已提交</ElRadioButton>
      </ElRadioGroup>
      <ElButton :icon="Refresh" :loading="loading" @click="refresh">刷新</ElButton>
    </header>
    <ElAlert v-if="loadError" type="error" :title="loadError" :closable="false" show-icon />
    <ElAlert v-else-if="countError" type="warning" title="今日未核实数量读取失败，请刷新重试。" :closable="false" show-icon />
    <ElTable v-if="!loadError" v-loading="loading" :data="rows" row-key="id" border :empty-text="status === 'PENDING' ? '所选日期没有待核实的报工' : '所选日期没有已提交的报工'">
      <ElTableColumn prop="task_number" label="生产任务单号" width="132" />
      <ElTableColumn prop="product_name" label="产品名称" min-width="130" />
      <ElTableColumn prop="operation_name" label="工序" min-width="100" />
      <ElTableColumn prop="display_name" label="名称 / 部位" min-width="110" />
      <ElTableColumn prop="employee_name" label="员工" width="104" />
      <ElTableColumn prop="workshop_name" label="车间" width="110" />
      <ElTableColumn label="生产线" width="78"><template #default="{ row }">{{ row.production_line ? `${row.production_line}线` : '—' }}</template></ElTableColumn>
      <ElTableColumn label="本次数量" width="100" align="right"><template #default="{ row }">{{ row.quantity }} {{ row.unit }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="105" fixed="right">
        <template #default="{ row }">
          <span v-if="row.status === 'CONFIRMED'">{{ row.quantity === 0 ? '零产量已核实' : '已提交' }}</span>
          <ElButton v-else-if="row.can_confirm" type="primary" link :loading="confirming === row.id" :disabled="!!confirming" @click="confirm(row)">
            {{ row.quantity === 0 ? '核实零产量' : '提交报工' }}
          </ElButton>
          <span v-else>待核实</span>
        </template>
      </ElTableColumn>
    </ElTable>
    <footer v-if="totalRows > pageSize">
      <ElPagination v-model:current-page="page" :page-size="pageSize" :total="totalRows" layout="total, prev, pager, next" @current-change="refresh" />
    </footer>
  </section>
  </AppWindowDialog>
</template>

<style scoped>
.wr-pending-entry .el-badge { margin-left: 6px; }
.wr-pending-list { min-width: 0; display: grid; gap: 12px; }
.wr-pending-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.wr-pending-toolbar > .el-button { margin-left: auto; }
.wr-pending-list footer { display: flex; justify-content: flex-end; }
</style>
