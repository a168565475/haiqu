<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { confirmPendingReport, fetchPendingReports, type PendingReportGroup, type PendingWorkReportLine } from '@/api/pendingWorkReports'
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

function productSections(rows: PendingWorkReportLine[]) {
  const sections = new Map<string, { title: string; product: PendingWorkReportLine; rows: PendingWorkReportLine[]; reports: Set<string> }>()
  for (const row of rows) {
    const key = JSON.stringify([row.product_name, row.product_base_name, row.product_specification, row.product_color, row.workshop_name])
    let section = sections.get(key)
    if (!section) {
      // 同规格重复排产时，派工快照用「第 N 行」区分两个产品。
      const variant = row.product_name.match(/（第\d+行）$/)?.[0] ?? ''
      const name = row.product_base_name || row.product_name
      section = { title: name.endsWith(variant) ? name : name + variant, product: row, rows: [], reports: new Set() }
      sections.set(key, section)
    }
    section.rows.push(row)
    if (row.report_number) section.reports.add(row.report_number)
  }
  return Array.from(sections.values())
}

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
        <header class="order-heading">
          <h3>{{ group.task_number }}</h3>
          <small>{{ group.employee_count }} 人 · {{ group.row_count }} 条</small>
        </header>
        <section v-for="part in productSections(group.rows)" :key="part.product.id" class="product-section">
          <h4>{{ part.title }}</h4>
          <dl class="product-facts">
            <template v-if="part.product.workshop_name"><dt>车间</dt><dd>{{ part.product.workshop_name }}</dd></template>
            <template v-if="part.product.product_specification"><dt>规格</dt><dd>{{ part.product.product_specification }}</dd></template>
            <template v-if="part.product.product_color"><dt>颜色</dt><dd>{{ part.product.product_color }}</dd></template>
          </dl>
          <table class="detail-table" :aria-label="part.title + ' · ' + part.product.workshop_name + '报工明细'">
            <colgroup><col class="who-col"><col><col class="qty-col"></colgroup>
            <thead><tr><th scope="col">员工</th><th scope="col">工序</th><th scope="col">数量</th></tr></thead>
            <tbody><tr v-for="row in part.rows" :key="row.id" class="pending-line">
              <td>{{ row.employee_name }}</td>
              <td>{{ row.operation_name }}
                <small v-if="row.display_name && row.display_name !== row.operation_name">部位 · {{ row.display_name }}</small>
                <small v-if="row.production_line">产线 · {{ row.production_line }} 线</small>
                <small v-if="part.reports.size > 1 && row.report_number">报工单 · {{ row.report_number }}</small>
              </td>
              <td class="quantity">{{ quantityText(row.quantity) }} <span>{{ row.unit }}</span>
                <small v-if="status === 'CONFIRMED' && !row.report_number && Number(row.quantity) === 0">未出单</small>
              </td>
            </tr></tbody>
          </table>
          <div v-if="part.reports.size" class="report-numbers"><span>报工单号</span><ul><li v-for="number in part.reports" :key="number">{{ number }}</li></ul></div>
        </section>
        <footer v-if="status === 'PENDING' && group.can_confirm && auth.hasPermission('workshop_reporting.add_workreport')" class="order-actions">
          <template v-if="completion === group.task_id">
            <p>本次核实将完成生产计划。</p>
            <button class="cancel-submit" type="button" :disabled="busy" @click="completion = ''">取消</button>
            <button class="submit" type="button" :disabled="busy" @click="confirm(group, true)">完成计划并提交</button>
          </template>
          <button v-else class="submit" type="button" :disabled="busy" @click="confirm(group)">核实并提交此任务单</button>
        </footer>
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
.pending-reports { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
.pending-reports h2, .pending-reports h3, .pending-reports p { margin: 0; }
.pending-reports h2, .pending-reports h3 { font-size: 16px; }
.pending-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.status-filter { display: inline-flex; justify-self: start; padding: 3px; border-radius: 10px; background: var(--mobile-surface); }
.status-filter button { border: 0; padding: 7px 14px; min-height: 40px; border-radius: 8px; color: var(--mobile-muted); background: transparent; }
.status-filter button[aria-pressed="true"] { color: var(--mobile-primary); background: var(--mobile-primary-soft); font-weight: 600; }
.pending-toolbar input { min-height: 42px; border: 1px solid var(--mobile-border); background: var(--mobile-surface); border-radius: 8px; padding-inline: 6px; color: inherit; }
.pending-row { min-width: 0; border: 1px solid var(--mobile-border); padding: 0; overflow-wrap: anywhere; }
h2 small, .order-heading small { font-size: 13px; font-weight: 500; color: var(--mobile-muted); }
.order-heading { display: flex; align-items: baseline; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px; padding: 12px 14px; border-bottom: 1px solid var(--mobile-border); }
.order-heading h3 { font-size: 17px; }
.product-section { padding: 12px 14px; }
.product-section + .product-section { border-top: 1px solid var(--mobile-border); }
.product-section h4 { margin: 0; font-size: 15px; line-height: 1.5; }
.product-facts { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 2px 9px; margin: 5px 0 10px; font-size: 13px; }
.product-facts dt, .detail-table small, .report-numbers > span { color: var(--mobile-muted); }
.product-facts dd { margin: 0; }
.detail-table { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 14px; line-height: 1.45; }
.who-col { width: 24%; }
.qty-col { width: 25%; }
.detail-table :is(th, td) { padding: 8px 6px; text-align: left; vertical-align: top; }
.detail-table th { background: var(--mobile-canvas); color: var(--mobile-muted); font-size: 12px; font-weight: 600; }
.detail-table tr + tr td { border-top: 1px solid var(--mobile-border); }
.detail-table :is(th, td):last-child { text-align: right; }
.detail-table small { display: block; margin-top: 2px; font-size: 12px; }
.quantity { font-weight: 650; font-variant-numeric: tabular-nums; }
.quantity span { font-size: 12px; font-weight: 500; }
.order-actions { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 14px; border-top: 1px solid var(--mobile-border); }
.order-actions p { flex-basis: 100%; font-size: 14px; }
.order-actions button { min-height: 42px; border-radius: 8px; padding: 8px 12px; font-weight: 600; }
.submit { flex: 1; border: 0; background: var(--mobile-primary); color: #fff; }
.cancel-submit { color: var(--mobile-text); background: var(--mobile-surface); border: 1px solid var(--mobile-border); }
.order-actions button:disabled { opacity: .55; }
.report-numbers { display: flex; align-items: baseline; gap: 8px; padding-top: 6px; font-size: 13px; }
.report-numbers > span { flex-shrink: 0; }
.report-numbers ul { display: flex; flex-wrap: wrap; gap: 0 12px; min-width: 0; margin: 0; padding: 0; list-style: none; }
</style>
