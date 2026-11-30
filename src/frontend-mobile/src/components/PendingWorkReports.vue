<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { confirmPendingReport, fetchPendingReports, type PendingReportGroup } from '@/api/pendingWorkReports'
import { useAuthStore } from '@/stores/auth'
import { errorMessage } from '@/utils/errors'
import { needsCompletionConfirmation, quantityText, shanghaiToday, validProductionDate } from '@/utils/reporting'

const emit = defineEmits<{ refreshCount: [] }>()
const auth = useAuthStore()
let today = shanghaiToday()
const date = ref(today)
const status = ref<PendingReportGroup['status']>('PENDING')
const statusLabel = computed(() => status.value === 'PENDING' ? '待提交' : '已提交')
const list = ref<PendingReportGroup[]>([])
const page = ref(1)
const pages = ref(0)
const total = ref(0)
const loading = ref(false)
const submitting = ref('')
const completion = ref('')
const error = ref('')
const notice = ref('')
const busy = computed(() => loading.value || Boolean(submitting.value))

async function load(target = 1, keepRows = false) {
  if (!keepRows) {
    list.value = []
    total.value = 0
    pages.value = 0
  }
  completion.value = ''
  error.value = ''
  if (!validProductionDate(date.value)) { error.value = '请选择有效日期。'; return }
  loading.value = true
  try {
    const result = await fetchPendingReports(date.value, target, status.value)
    list.value = result.data
    total.value = result.meta.total
    pages.value = Math.ceil(result.meta.total / result.meta.page_size)
    page.value = result.meta.page
  } catch (cause) {
    if (target > 1 && (cause as { response?: { status: number } })?.response?.status === 404) { await load(); return }
    error.value = errorMessage(cause, '报工记录读取失败。')
  }
  finally { loading.value = false }
}

function refresh() {
  notice.value = ''
  emit('refreshCount')
  void load()
}

function refreshWhenIdle() {
  if (busy.value || completion.value) return
  const latest = shanghaiToday()
  if (date.value === today) date.value = latest
  today = latest
  void load(page.value, true)
}
defineExpose({ refreshWhenIdle })

async function confirm(group: PendingReportGroup, completePlan = false) {
  if (busy.value || group.status !== 'PENDING' || !group.can_confirm || !auth.hasPermission('workshop_reporting.add_workreport')) return
  submitting.value = group.task_id
  notice.value = ''
  error.value = ''
  try {
    await confirmPendingReport(group, completePlan)
    notice.value = group.task_number + ' 的报工已核实。'
    emit('refreshCount')
    await load(list.value.length === 1 && page.value > 1 ? page.value - 1 : page.value)
  } catch (cause) {
    if (needsCompletionConfirmation(cause)) completion.value = group.task_id
    else {
      completion.value = ''
      list.value = []
      error.value = errorMessage(cause, '核实结果未确认，请刷新记录。')
    }
  } finally { submitting.value = '' }
}
onMounted(() => load())
</script>

<template>
  <section class="pending-reports">
    <div class="pending-toolbar">
      <label>报工日期 <input v-model="date" aria-label="报工日期" type="date" :max="shanghaiToday()" :disabled="busy" @change="refresh"></label>
      <button class="action-link" type="button" :disabled="busy" @click="refresh">刷新</button>
    </div>
    <div class="status-filter" aria-label="报工状态">
      <button v-for="option in [{ key: 'PENDING', label: '待提交' }, { key: 'CONFIRMED', label: '已提交' }] as const" :key="option.key" type="button"
        :aria-pressed="status === option.key" :disabled="busy" @click="status = option.key; refresh()">{{ option.label }}</button>
    </div>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="loading && !list.length" role="status">正在读取报工记录…</p>
    <p v-else-if="error" class="error-panel" role="alert">{{ error }}</p>
    <p v-else-if="!list.length" class="section-card">当天没有{{ statusLabel }}的报工。</p>
    <template v-else>
      <h2>{{ statusLabel }} <small>{{ total }} 个任务单</small></h2>
      <article v-for="group in list" :key="group.task_id" class="section-card pending-row">
        <div class="pending-toolbar"><h3>{{ group.task_number }}</h3><small>{{ group.employee_count }} 人 · {{ group.row_count }} 条</small></div>
        <div v-for="row in group.rows" :key="row.id" class="pending-line">
          <div class="pending-operation"><strong>{{ row.employee_name }} · {{ row.operation_name }}</strong><strong>{{ quantityText(row.quantity) }} {{ row.unit }}</strong></div>
          <p>{{ row.product_name }}<span v-if="row.display_name && row.display_name !== row.operation_name"> · {{ row.display_name }}</span> · {{ row.workshop_name }}<span v-if="row.production_line"> · {{ row.production_line }} 线</span></p>
        </div>
        <p v-if="group.reports.length">报工单号 · {{ group.reports.map(report => report.report_number).join('、') }}</p>
        <template v-if="completion === group.task_id">
          <p>本次核实将完成生产计划。</p>
          <button class="action-link" type="button" :disabled="busy" @click="completion = ''">取消</button>
          <button class="action-link" type="button" :disabled="busy" @click="confirm(group, true)">完成计划并提交</button>
        </template>
        <button v-else-if="status === 'PENDING' && group.can_confirm && auth.hasPermission('workshop_reporting.add_workreport')" class="action-link" type="button" :disabled="busy" @click="confirm(group)">核实并提交此任务单</button>
      </article>
      <div v-if="pages > 1" class="pending-toolbar">
        <button class="action-link" type="button" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
        <span>{{ page }} / {{ pages }}</span>
        <button class="action-link" type="button" :disabled="busy || page >= pages" @click="load(page + 1)">下一页</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.pending-reports { display: grid; gap: 10px; }
.pending-reports h2, .pending-reports h3, .pending-reports p { margin: 0; }
.pending-reports h2, .pending-reports h3 { font-size: 16px; }
.pending-toolbar, .pending-operation { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.pending-toolbar { flex-wrap: wrap; }
.status-filter { display: inline-flex; justify-self: start; padding: 3px; border-radius: 10px; background: var(--mobile-surface); }
.status-filter button { border: 0; padding: 7px 14px; min-height: 40px; border-radius: 8px; color: var(--mobile-muted); background: transparent; }
.status-filter button[aria-pressed="true"] { color: var(--mobile-primary); background: var(--mobile-primary-soft); font-weight: 600; }
.pending-toolbar input { min-height: 42px; border: 1px solid var(--mobile-border); background: var(--mobile-surface); border-radius: 8px; padding-inline: 6px; color: inherit; }
.pending-row { overflow-wrap: anywhere; }
.pending-row p { margin-top: 4px; }
.pending-line { padding: 10px 0; }
.pending-line + .pending-line { border-top: 1px solid var(--mobile-border); }
.pending-row p, h2 small { color: var(--mobile-muted); font-size: 14px; }
.pending-row .action-link { min-height: 42px; margin-top: 4px; }
.pending-operation strong:last-child { flex-shrink: 0; font-variant-numeric: tabular-nums; color: var(--mobile-primary); }
</style>
