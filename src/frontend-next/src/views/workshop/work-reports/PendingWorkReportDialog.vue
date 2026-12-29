<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import PendingQuantity from '@/components/workshop/PendingQuantity.vue'
import { confirmPendingWorkReportOrder, fetchPendingWorkReportCount, fetchPendingWorkReportOrders } from '@/api/workshopReporting'
import type { PendingWorkReport, PendingWorkReportOrder } from '@/types/workshopReporting'

const emit = defineEmits<{ confirmed: [] }>()
const open = ref(false)
const count = ref<number | null>(null)
const countError = ref(false)
const orders = ref<PendingWorkReportOrder[]>([])
const selectedId = ref('')
const selectedOrder = computed(() => orders.value.find(order => order.task_id === selectedId.value))
const totalOrders = ref(0)
const page = ref(1)
const pageSize = 20
const dateFormatter = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
const today = ref(dateFormatter.format(new Date()))
const selectedDate = ref('')
const status = ref<PendingWorkReport['status']>('PENDING')
const loading = ref(false)
const confirming = ref('')
const confirmedCount = ref(0)
/** 正在改数量的那一条，没改完不能提交 */
const editing = ref('')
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
  loading.value = true
  loadError.value = ''
  try {
    const readCount = refreshTodayCount(current)
    if (open.value) {
      const result = await fetchPendingWorkReportOrders(page.value, pageSize, selectedDate.value || undefined, status.value)
      if (current !== request) return
      totalOrders.value = result.meta.total
      const lastPage = Math.max(1, Math.ceil(result.meta.total / pageSize))
      if (page.value > lastPage) {
        page.value = lastPage
        await refresh()
        return
      }
      orders.value = result.data
      if (!selectedOrder.value) selectedId.value = orders.value[0]?.task_id || ''
    }
    await readCount
  } catch (error) {
    if (current !== request) return
    if (page.value > 1 && (error as { response?: { status?: number } }).response?.status === 404) {
      page.value = 1
      await refresh()
      return
    }
    orders.value = []
    totalOrders.value = 0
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
  orders.value = []
  selectedId.value = ''
  editing.value = ''
  void refresh()
}

function selectOrder(id: string) {
  selectedId.value = id
  editing.value = ''
}

function selectDate(value: string) {
  selectedDate.value = value === today.value ? '' : value
  resetPage()
}
function resetPage() {
  page.value = 1
  orders.value = []
  selectedId.value = ''
  editing.value = ''
  void refresh()
}

async function confirm(order: PendingWorkReportOrder) {
  if (confirming.value) return
  confirming.value = order.task_id
  try {
    try {
      await confirmPendingWorkReportOrder(order)
    } catch (error) {
      if (!errorBody(error)?.field_errors?.confirm_plan_completion) throw error
      await ElMessageBox.confirm('本次报工后所有工序均已完成，确认完成该生产计划吗？', '确认完成生产计划', {
        type: 'warning', confirmButtonText: '确认完成并提交', cancelButtonText: '取消',
      })
      await confirmPendingWorkReportOrder(order, true)
    }
    ElMessage.success(`${order.task_number} 的报工已全部核实。`)
    confirmedCount.value += 1
    if (order.rows.some(line => line.quantity > 0)) emit('confirmed')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorBody(error)?.message || '提交结果未确认，请刷新核对。')
  } finally {
    confirming.value = ''
    await refresh()
  }
}

function refreshVisible() {
  if (document.visibilityState === 'visible' && !confirming.value && !loading.value && !editing.value) void refresh()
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
// 只给新界面的操作引导用：打开窗口，看进行到哪一步。
defineExpose({ openPending, open, loading, confirming, orders, selectedOrder, status, confirmedCount })
</script>

<template>
  <ElButton class="erp-button-motion wr-pending-entry" aria-haspopup="dialog" @click="openPending">
    今日待提交<ElBadge v-if="count" :value="String(count)" :aria-label="`${count} 条未核实`" />
  </ElButton>
  <AppWindowDialog v-model="open" title="今日待提交" :width="1600" :height="570" :auto-max-height-ratio="0.9" destroy-on-close :minimizable="false">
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
    <div v-if="!loadError" v-loading="loading" class="pending-columns">
      <section class="pending-panel" aria-label="生产任务单列表">
        <header class="pending-panel-header"><h3>生产任务单</h3><small>共 {{ totalOrders }} 单</small></header>
        <div class="pending-order-scroll"><table class="pending-orders">
          <thead><tr><th>生产任务单号</th><th>生产日期</th></tr></thead>
          <tbody>
            <tr v-for="order in orders" :key="order.task_id" :class="{ selected: order === selectedOrder }" @click="selectOrder(order.task_id)">
              <td><button type="button" :aria-pressed="order === selectedOrder" @click.stop="selectOrder(order.task_id)">{{ order.task_number }}</button></td>
              <td>{{ order.work_date }}</td>
            </tr>
          </tbody>
        </table></div>
        <ElEmpty v-if="!loading && !orders.length" :image-size="56" description="所选日期暂无任务单" />
        <footer v-if="totalOrders > pageSize">
          <ElPagination v-model:current-page="page" size="small" :page-size="pageSize" :total="totalOrders" layout="prev, slot, next" @current-change="refresh">{{ page }} / {{ Math.ceil(totalOrders / pageSize) }}</ElPagination>
        </footer>
      </section>
      <section class="pending-panel" aria-label="任务单报工明细">
        <header class="pending-panel-header">
          <div><h3>报工明细<span v-if="selectedOrder"> · {{ selectedOrder.task_number }}</span></h3><small v-if="selectedOrder">{{ selectedOrder.employee_count }} 名员工 · {{ selectedOrder.row_count }} 条明细</small></div>
          <ElButton v-if="status === 'PENDING' && selectedOrder?.can_confirm" type="primary" :loading="!!confirming" :disabled="!!editing" @click="confirm(selectedOrder)">整单提交</ElButton>
        </header>
        <ElTable :data="selectedOrder?.rows || []" row-key="id" border class="pending-details"
          :empty-text="status === 'PENDING' ? '所选日期没有待核实的报工' : '所选日期没有已提交的报工'">
          <ElTableColumn prop="product_base_name" label="产品名称" min-width="125" />
          <ElTableColumn label="规格" min-width="134"><template #default="{ row }">{{ row.product_specification || '—' }}</template></ElTableColumn>
          <ElTableColumn label="颜色" min-width="63"><template #default="{ row }">{{ row.product_color || '—' }}</template></ElTableColumn>
          <ElTableColumn prop="operation_name" label="工序" min-width="102" />
          <ElTableColumn prop="display_name" label="名称 / 部位" min-width="135" />
          <ElTableColumn prop="employee_name" label="员工" min-width="80" />
          <ElTableColumn prop="workshop_name" label="车间" min-width="88" />
          <ElTableColumn label="生产线" min-width="68"><template #default="{ row }">{{ row.production_line ? `${row.production_line}线` : '—' }}</template></ElTableColumn>
          <ElTableColumn label="本次数量" :min-width="status === 'PENDING' ? 176 : 110" align="right"><template #default="{ row }">
            <PendingQuantity v-model:editing="editing" :row="row" :editable="status === 'PENDING' && !!selectedOrder?.can_confirm" @changed="refresh" />
          </template></ElTableColumn>
          <ElTableColumn prop="unit" label="单位" min-width="54" />
          <ElTableColumn v-if="status === 'CONFIRMED'" label="状态" min-width="100"><template #default="{ row }">{{ row.quantity === 0 ? '零产量已核实' : '已提交' }}</template></ElTableColumn>
          <ElTableColumn v-if="status === 'CONFIRMED'" label="正式报工编号" min-width="154"><template #default="{ row }"><span class="report-reference">{{ row.report_number || '—' }}</span></template></ElTableColumn>
        </ElTable>
      </section>
    </div>
  </section>
  </AppWindowDialog>
</template>

<style scoped>
.wr-pending-entry .el-badge { margin-left: 6px; }
.wr-pending-list { min-width: 0; display: grid; gap: 16px; container-type: inline-size; }
.wr-pending-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.wr-pending-toolbar > .el-button { margin-left: auto; }
.pending-columns { display: grid; grid-template-columns: clamp(238px, 20%, 304px) minmax(0, 1fr); align-items: start; gap: 14px; }
.pending-panel { min-width: 0; }
.pending-panel-header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; min-height: 42px; box-sizing: border-box; padding: 0 0 10px; gap: 8px; }
.pending-panel-header div { display: flex; align-items: baseline; flex-wrap: wrap; gap: 12px; }
.pending-panel-header h3 { margin: 0; font-size: 17px; font-weight: 600; }
.pending-panel-header small { color: var(--erp-color-text-secondary); font-size: 12px; }
.pending-order-scroll { max-height: max(160px, calc(90vh - 235px)); overflow-y: auto; }
.pending-orders { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 13px; }
.pending-orders th, .pending-orders td { height: 40px; padding: 5px 10px; text-align: left; box-sizing: border-box; border: 1px solid var(--erp-color-border); overflow-wrap: anywhere; }
.pending-orders th { position: sticky; top: 0; color: var(--erp-table-text); background: var(--erp-table-header-background); }
.pending-orders td { cursor: pointer; }
.pending-orders button { border: 0; padding: 3px 0; background: transparent; color: inherit; font: inherit; font-weight: 600; cursor: pointer; }
.pending-orders .selected td { background: var(--erp-table-selected); }
.pending-orders .selected td:first-child { box-shadow: inset 3px 0 var(--erp-color-brand); }
.pending-details :deep(.cell) { padding-inline: 9px; white-space: normal; text-overflow: clip; overflow-wrap: anywhere; }
.report-reference { user-select: all; }
.pending-panel footer { display: flex; justify-content: center; padding: 8px; }
@container (max-width: 1130px) {
  .pending-columns { grid-template-columns: minmax(0, 1fr); }
  .pending-order-scroll { max-height: 210px; }
}
</style>
