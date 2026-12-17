<script setup lang="ts">
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { onPageReturn } from '@/composables/usePageActive'
import { computed, onMounted, ref, watch } from 'vue'
import { AxiosError, isCancel } from 'axios'
import { Reading, Refresh, Search } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'

import { fetchScheduleItems, fetchSchedulePlanCategories } from '@/api/productionScheduling'
import { internalReceiptTitle } from '@/utils/internalReceipt'
import { fetchPlanWageStatuses } from '@/api/workshopReporting'
import { workshopTrainingAvailable } from '@/api/workshopTraining'
import { useAuthStore } from '@/stores/auth'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import type { PlanCategory, ScheduleItem } from '@/types/productionScheduling'
import type { MetalReceiptSource } from '@/types/internalReceipt'
import { metalReceiptPendingKey } from '@/utils/metalReceipt'
import type { PlanWageStatus } from '@/types/workshopReporting'
import { formatWageMoney, sumWageAmounts } from '@/utils/wageMoney'
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue'
import ProductListSummary from '@/components/common/ProductListSummary.vue'
import WorkshopPlanTaskActions from './WorkshopPlanTaskActions.vue'
import { compactValues, workshopPlanTasks, type WorkshopPlanAction, type WorkshopPlanTask } from './workshopPlanTasks'
import EmployeeAssignmentsDialog from '@/components/workshop/EmployeeAssignmentsDialog.vue'
import AssemblyFinishedReceiptDialog from '@/views/inventory/AssemblyFinishedReceiptDialog.vue'
import WageSchemeDetailDialog from '@/views/workshop/wage-schemes/WageSchemeDetailDialog.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
let pendingSourceKey = ''
const owned = useIdentityOwnedStorage({ storage: 'session', key: uid => `${pendingSourceKey}:user:${uid}`, legacyKeys: () => [pendingSourceKey] })
const canReceiveFinished = computed(() => auth.hasPermission('inventory.add_finishedgoodsreceipt'))
const canReceiveSemi = computed(() => auth.user?.is_superuser || (auth.hasPermission('inventory.add_internalsemifinishedreceipt') && auth.hasPermission('inventory.view_internalsemifinishedreceipt')))
const canViewMetalProcessing = computed(() => auth.user?.is_superuser || auth.hasPermission('material_issues.view_metalprocessingsource'))
const canViewMaterialIssue = computed(() => auth.user?.is_superuser || auth.hasPermission('material_issues.view_materialissue'))
const canCreateMaterialIssue = computed(() => auth.user?.is_superuser || (
  auth.hasPermission('material_issues.add_materialissue')
  && auth.hasPermission('material_issues.view_materialissue')
))
const canManageWageScheme = computed(() => auth.user?.is_superuser || auth.hasPermission('workshop_reporting.view_wagescheme'))
const canCreateWageScheme = computed(() => auth.user?.is_superuser || (
  auth.hasPermission('workshop_reporting.add_wagescheme')
  && auth.hasPermission('workshop_reporting.view_wagescheme')
  && auth.hasPermission('workshop_reporting.submit_wagescheme')
))
const canCreateWorkReport = computed(() => auth.user?.is_superuser || (
  auth.hasPermission('workshop_reporting.add_workreport')
  && auth.hasPermission('workshop_reporting.view_workreport')
))
const canViewWorkReport = computed(() => auth.user?.is_superuser || auth.hasPermission('workshop_reporting.view_workreport'))
const configs: Record<string, { category: PlanCategory; title: string; date: string }> = {
  'workshop-metalworking-plan': { category: 'METAL', title: '金工计划', date: '金工回货日期' },
  'workshop-cutting-plan': { category: 'CUTTING', title: '裁剪计划', date: '车缝回货日期' },
  'workshop-sewing-plan': { category: 'SEWING', title: '车缝计划', date: '车缝回货日期' },
  'workshop-assembly-plan': { category: 'ASSEMBLY', title: '装配计划', date: '成品入库日期' },
}
const planTabs = [
  { routeName: 'workshop-metalworking-plan', label: '金工计划' },
  { routeName: 'workshop-cutting-plan', label: '裁剪计划' },
  { routeName: 'workshop-sewing-plan', label: '车缝计划' },
  { routeName: 'workshop-assembly-plan', label: '装配计划' },
]
const config = computed(() => configs[String(route.name)] || configs['workshop-metalworking-plan'])
const activePlanName = computed(() => String(route.name || 'workshop-metalworking-plan'))
const planCategories = ref<PlanCategory[] | null>(null)
const availablePlanTabs = computed(() => planTabs.filter(tab => planCategories.value?.includes(configs[tab.routeName]!.category)))
const trainingWorkshop = computed(() => {
  const category = config.value.category
  if (!auth.identityReady || !planCategories.value?.includes(category) || '__HQ_TRAINING__' in window) return
  return category === 'CUTTING' ? 'SEWING' : category
})
const showTraining = ref(false)
watch([trainingWorkshop, () => auth.identityRequestGeneration], async ([workshop], _, cleanup) => {
  showTraining.value = false
  if (!workshop) return
  const request = new AbortController()
  cleanup(() => request.abort())
  try {
    const available = await workshopTrainingAvailable(request.signal, workshop)
    if (!request.signal.aborted) showTraining.value = available
  } catch (cause) {
    if (!request.signal.aborted) console.warn('未能读取作业计划的新手引导入口', cause)
  }
}, { immediate: true, flush: 'sync' })
function openTraining() {
  if (auth.user?.is_superuser) {
    void router.push({ name: 'workshop-training-data', query: { workshop: trainingWorkshop.value, device: 'desktop' } })
  } else {
    window.location.assign('/api/workshop-training/open/?device=desktop')
  }
}
const rows = ref<ScheduleItem[]>([])
const tasks = computed(() => workshopPlanTasks(rows.value))
const wageStatuses = ref<Record<string, PlanWageStatus>>({})
const loading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = ref(50)
const search = ref(typeof route.query.search === 'string' ? route.query.search : '')
const dateRange = ref<[string, string] | []>([])
const errorMessage = ref('')
const wageStatusError = ref('')
const wageDetailVisible = ref(false)
const assignmentsOpen = ref(false)
const wageDetailSchemeId = ref<string | null>(null)
const finishedReceiptPlanId = ref<string | null>(null)
const shanghaiToday = () => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date())
let requestSequence = 0
function errorText(error: unknown) {
  if (!(error instanceof AxiosError)) return `${config.value.title}加载失败。`
  const data = error.response?.data as { error?: { message?: string } } | undefined
  return data?.error?.message || `${config.value.title}加载失败。`
}
let appliedSearch = search.value.trim()
function load() {
  appliedSearch = search.value.trim()
  return loadPlan()
}
async function loadPlan() {
  if (!owned.isCurrent()) { errorMessage.value = '身份尚未核验或已变化，请核验身份后重新打开本页。'; return }
  const current = ++requestSequence
  loading.value = true
  try {
    owned.assertCurrent()
    if (planCategories.value === null) {
      const categories = await fetchSchedulePlanCategories()
      owned.assertCurrent()
      if (current !== requestSequence) return
      planCategories.value = categories
    }
    if (!planCategories.value.includes(config.value.category)) {
      rows.value = []; total.value = 0; wageStatuses.value = {}; wageStatusError.value = ''; errorMessage.value = ''
      const first = availablePlanTabs.value[0]
      if (first && await router.replace({ name: first.routeName, query: route.query })) {
        errorMessage.value = '无法打开已授权的作业计划，请重试。'
      }
      return
    }
    const result = await fetchScheduleItems({ category: config.value.category, page_by: 'task', page: page.value, page_size: pageSize.value, search: appliedSearch || undefined, date_from: dateRange.value[0] || undefined, date_to: dateRange.value[1] || undefined, schedule_id: route.query.schedule_id || undefined, schedule_product_id: route.query.schedule_product_id || undefined })
    owned.assertCurrent()
    if (current !== requestSequence) return
    rows.value = result.data; total.value = result.meta.total; errorMessage.value = ''
    wageStatuses.value = {}
    wageStatusError.value = ''
    if (result.data.length) {
      try {
        owned.assertCurrent()
        const requests = []
        const productionDate = shanghaiToday()
        for (let offset = 0; offset < result.data.length; offset += 100) {
          requests.push(fetchPlanWageStatuses({
            schedule_product_ids: result.data.slice(offset, offset + 100).map(item => item.id).join(','),
            production_date: productionDate, plan_category: config.value.category,
          }))
        }
        const statuses = (await Promise.all(requests)).flat()
        owned.assertCurrent()
        if (current !== requestSequence) return
        wageStatuses.value = Object.fromEntries(statuses.map(item => [item.schedule_product_id, item]))
        wageStatusError.value = ''
      } catch (cause) {
        if (isCancel(cause) || !owned.isCurrent() || current !== requestSequence) return
        wageStatuses.value = {}
        wageStatusError.value = '工价状态加载失败，报工入口已停用，请刷新重试。'
      }
    }
  } catch (error) { if (!isCancel(error) && owned.isCurrent() && current === requestSequence) { rows.value = []; total.value = 0; errorMessage.value = errorText(error) } }
  finally { if (owned.isCurrent() && current === requestSequence) loading.value = false }
}
function apply() { page.value = 1; void load() }
function pendingReceipt(key: string): { pending?: boolean; reason?: string } {
  if (!owned.isCurrent()) return { reason: '身份尚未核验或已变化，请核验身份后重新打开本页。' }
  pendingSourceKey = key
  try {
    if (owned.legacyExists()) return { reason: '发现历史无主待核对记录，已原样隔离保留，请联系管理员人工核对，不能另建请求绕过。' }
    return { pending: owned.read() !== null }
  } catch {
    // 无主或其他用户的记录不算当前用户待核对记录；存储不可读时关闭入口。
    console.warn('无法读取当前用户待核对入库标记，入口已停用。')
    return { reason: '无法读取当前用户待核对记录，入口已停用，请联系管理员人工核对。' }
  }
}
function receiptEntryBlockReason(row: ScheduleItem): string {
  if (owned.isCurrent() && row.production_task_status === 'IN_PRODUCTION') return ''
  const status = pendingReceipt(`internal-receipt-pending:${row.id}:${config.value.category}`)
  return status.reason || (status.pending ? '' : '仅生产中的订单可入库')
}
function finishedReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
  let source = task.members.find(row => row.production_task_status === 'IN_PRODUCTION')
  let reason = source ? undefined : '仅生产中的订单可入库'
  // 旧版按颜色保存了待核对请求，优先从原计划进入，沿用原请求编号。
  for (const row of task.members) {
    const status = pendingReceipt(`assembly-receipt:${row.id}`)
    if (status.reason) { reason = status.reason; break }
    if (status.pending) { source = row; reason = undefined; break }
  }
  return { label: '成品入库', reason, run: () => {
    if (source) finishedReceiptPlanId.value = source.id
  } }
}
function metalReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
  const taskSource = { production_task_id: task.id }
  const plans = task.members.map(row => ({ schedule_product_id: row.id }))
  let source: MetalReceiptSource = plans.length > 1 ? taskSource : plans[0]!
  let reason = task.members.every(row => row.production_task_status === 'IN_PRODUCTION') ? undefined : '仅生产中的订单可入库'
  // 款数变化后也要按原来源核对，不能用新请求覆盖之前未确认的提交。
  for (const candidate of [taskSource, ...plans]) {
    const status = pendingReceipt(metalReceiptPendingKey(candidate))
    if (status.reason) { reason = status.reason; break }
    if (status.pending) { source = candidate; reason = undefined; break }
  }
  return { label: '半成品入库', reason, run: () => {
    void router.push({ name: 'internal-semi-receipt', query: { ...source, plan_category: 'METAL' } })
  } }
}
function closeFinishedReceipt() {
  finishedReceiptPlanId.value = null
  if (route.query.receipt_plan_id === undefined) return
  const query = { ...route.query }
  delete query.receipt_plan_id
  void router.replace({ query })
}
function changePlan(name: string | number) {
  const target = availablePlanTabs.value.find(item => item.routeName === String(name))
  if (!target) return false
  if (target.routeName === activePlanName.value) return true
  const query = { ...route.query }
  if (search.value.trim()) query.search = search.value.trim()
  else delete query.search
  void router.push({ name: target.routeName, query })
  // 目标车间由另一个页面承载，原页面的车间高亮仍由自己的路由决定。
  return false
}
function createMaterialIssue(row: ScheduleItem) {
  void router.push({
    name: 'material-issue-new',
    query: {
      production_task_id: row.production_task_id,
      product_line_id: row.product_line_id,
      schedule_product_id: row.id,
      plan_category: config.value.category,
    },
  })
}
function openMaterialIssueRecords(task: WorkshopPlanTask) {
  void router.push({ name: 'material-issues', query: { production_task_id: task.id } })
}
function openMetalProcessing(row: ScheduleItem) {
  if (config.value.category !== 'METAL' || !canViewMetalProcessing.value) return
  void router.push({ name: 'workshop-metal-processing', query: {
    production_task_id: row.production_task_id, product_line_id: row.product_line_id,
  } })
}
function openWageScheme(row: ScheduleItem) {
  const schemeId = wageStatuses.value[row.id]?.scheme_id
  if (schemeId) {
    wageDetailSchemeId.value = schemeId
    wageDetailVisible.value = true
    return
  }
  void router.push({ name: 'wage-scheme-new', query: { schedule_product_id: row.id, workshop_id: wageStatuses.value[row.id]?.workshop_id || undefined, craft_id: wageStatuses.value[row.id]?.craft_id || undefined } })
}
function openWorkReport(row: ScheduleItem) {
  void router.push({ name: 'work-report-new', query: { schedule_product_id: row.id, workshop_id: wageStatuses.value[row.id]?.workshop_id || undefined, craft_id: wageStatuses.value[row.id]?.craft_id || undefined } })
}
function openWorkReportRecords(task: WorkshopPlanTask) {
  const values = task.members.map(wageStatus).filter(value => value?.workshop_id)
  if (!values.length) return
  const workshops = new Set(values.map(value => value!.workshop_id))
  const crafts = new Set(values.map(value => value!.craft_id))
  const category = config.value.category
  void router.push({ name: 'work-report-days', query: { production_task_id: task.id, workshop_id: workshops.size === 1 ? values[0]!.workshop_id || undefined : undefined, craft_id: crafts.size === 1 ? values[0]!.craft_id || undefined : undefined,
    ...(category === 'CUTTING' || category === 'SEWING' ? { plan_category: category } : {}),
  } })
}
function actionsForTask(task: WorkshopPlanTask): WorkshopPlanAction[] {
  const { members } = task
  const category = config.value.category
  const actions: WorkshopPlanAction[] = []
  const hasWork = (row: ScheduleItem) => category !== 'SEWING' || row.planned_quantity > 0
  if (category === 'METAL') {
    if (canReceiveSemi.value) actions.push(metalReceiptAction(task))
    if (canViewMetalProcessing.value) actions.push({ label: '金工完成登记', testId: 'plan-metal-processing-entry', members, run: openMetalProcessing })
  } else if (category === 'ASSEMBLY') {
    if (canReceiveFinished.value) actions.push(finishedReceiptAction(task))
  } else {
    const receiptMembers = members.filter(row => !receiptEntryBlockReason(row) && (hasWork(row) || row.production_task_status !== 'IN_PRODUCTION'))
    const receiptScope = { members: receiptMembers, reason: receiptMembers.length ? undefined : receiptEntryBlockReason(members[0]!) || '尚无分配给本厂的部位' }
    if (canReceiveSemi.value && ['CUTTING', 'SEWING'].includes(category)) {
      actions.push({ label: internalReceiptTitle(category), reason: receiptScope.reason, run: () => {
        void router.push({ name: 'internal-semi-receipt', query: { schedule_id: members[0]!.schedule_id, plan_category: category } })
      } })
    }
  }
  if (canCreateMaterialIssue.value) {
    const issueMembers = members.filter(row => ['READY', 'IN_PRODUCTION'].includes(row.production_task_status) && hasWork(row))
    const taskIssue = issueMembers.length > (category === 'METAL' ? 1 : 0)
    actions.push(taskIssue
      ? { label: '生产领料', run: () => { void router.push({ name: 'material-issue-new', query: {
          production_task_id: task.id, plan_category: category, issue_scope: `TASK_${category}`,
        } }) } }
      : { label: '生产领料', members: issueMembers, run: createMaterialIssue })
  }
  if (canViewMaterialIssue.value) actions.push({ label: '查看领料记录', run: () => openMaterialIssueRecords(task) })
  if (canManageWageScheme.value) {
    const existing = members.filter((row, i) => wageStatus(row)?.scheme_id && members.findIndex(other => wageStatus(other)?.scheme_id === wageStatus(row)?.scheme_id) === i)
    const available = members.filter((row, i) => !wageStatus(row)?.scheme_id && wageStatus(row)?.craft_id && members.findIndex(other => !wageStatus(other)?.scheme_id && wageStatus(other)?.craft_id === wageStatus(row)?.craft_id) === i)
    if (existing.length) actions.push({ label: '查看工价', members: existing, run: openWageScheme })
    if (canCreateWageScheme.value && (available.length || !existing.length)) actions.push({ label: '新建工价', members: available, memberLabel: row => row.craft_names.join('、'), run: openWageScheme })
  }
  if (canCreateWorkReport.value) actions.push({ label: '计件报工', members: members.filter((row, i) => wageStatus(row)?.can_report && members.findIndex(other => wageStatus(other)?.can_report && wageStatus(other)?.scheme_id === wageStatus(row)?.scheme_id) === i), run: openWorkReport })
  if (canViewWorkReport.value) {
    const row = members.find(row => wageStatus(row)?.workshop_id)
    actions.push({ label: '查看报工记录', reason: row ? undefined : '暂无可查看的车间', run: () => { if (row) openWorkReportRecords(task) } })
  }
  return actions
}
function wageStatus(row: ScheduleItem) { return wageStatuses.value[row.id] }
function wageStatusLabel(row: ScheduleItem) {
  const value = wageStatus(row)?.status
  if (!value && wageStatusError.value) return '状态加载失败'
  return ({ APPROVED: '工价已批准', PENDING_APPROVAL: '工价待审批', DRAFT: '工价草稿', RETURNED: '工价已退回', NO_EFFECTIVE_VERSION: '日期无工价', CONFLICT: '工价冲突', FORBIDDEN: '无车间权限', UNAVAILABLE: '范围异常', NOT_CREATED: '未建工价', SUPERSEDED: '旧工价' } as Record<string, string>)[value || 'NOT_CREATED']
}
function wageStatusTone(row: ScheduleItem) {
  const value = wageStatus(row)?.status
  if (!value && wageStatusError.value) return 'status-danger'
  return ({
    APPROVED: 'status-success', PENDING_APPROVAL: 'status-warning', DRAFT: 'status-neutral',
    RETURNED: 'status-danger', NO_EFFECTIVE_VERSION: 'status-warning', CONFLICT: 'status-danger',
    FORBIDDEN: 'status-neutral', UNAVAILABLE: 'status-danger', NOT_CREATED: 'status-neutral', SUPERSEDED: 'status-neutral',
  } as Record<string, string>)[value || 'NOT_CREATED']
}
function jobStatusTone(row: ScheduleItem) {
  return ({
    IN_PROGRESS: 'status-info', COMPLETED: 'status-success', PAUSED: 'status-warning', CANCELLED: 'status-danger',
  } as Record<string, string>)[wageStatus(row)?.plan_status || row.job_status] || 'status-neutral'
}
function jobStatusLabel(row: ScheduleItem) { return wageStatus(row)?.plan_status_display || row.job_status_display }
function progressLabel(row: ScheduleItem) {
  const status = wageStatus(row)
  if (!status && wageStatusError.value) return '加载失败'
  if (!status) return '—'
  return status?.progress_percent === null || status?.progress_percent === undefined
    ? '待设置工价'
    : `${status.progress_percent}%`
}
function taskTone(task: WorkshopPlanTask, getTone: (row: ScheduleItem) => string) {
  const tones = new Set(task.members.map(getTone))
  return tones.size === 1 ? getTone(task.members[0]!).replace('status-', 'erp-list-tag--') : 'erp-list-tag--neutral'
}
function taskProgress(task: WorkshopPlanTask) {
  const values = new Set(task.members.map(progressLabel))
  return values.size === 1 ? progressLabel(task.members[0]!) : '分款查看'
}
function taskWage(task: WorkshopPlanTask) {
  const amounts = task.members.map(row => wageStatus(row)?.estimated_wage)
  if (amounts.every(value => value == null)) return '—'
  if (amounts.some(value => value == null)) return '分款查看'
  return formatWageMoney(sumWageAmounts(amounts))
}
watch([() => route.name, () => route.query.search, () => route.query.schedule_id, () => route.query.schedule_product_id], () => {
  assignmentsOpen.value = false
  search.value = typeof route.query.search === 'string' ? route.query.search : ''
  dateRange.value = []
  apply()
})
watch([() => route.query.receipt_plan_id, () => config.value.category, canReceiveFinished],
  ([id, category, allowed]) => {
    finishedReceiptPlanId.value = allowed && category === 'ASSEMBLY' && typeof id === 'string' ? id : null
  }, { immediate: true })
onMounted(() => { void load() })
onPageReturn(loadPlan)
</script>

<template>
  <section class="schedule-page workshop-plan-list erp-glass-list" :data-testid="`workshop-plan-${config.category.toLowerCase()}`">
    <section v-glass-spotlight class="erp-list-filter">
    <header class="schedule-heading erp-list-heading">
      <div class="erp-list-title-row"><h1>作业计划</h1></div>
      <ElButton v-if="canViewWorkReport && planCategories?.includes(config.category)" class="erp-button-motion"
        type="primary" @click="assignmentsOpen = true">员工派工</ElButton>
      <ElButton v-if="showTraining" class="erp-button-motion" :icon="Reading" @click="openTraining">新手引导</ElButton>
    </header>
    <div class="schedule-filter-bar plan-filter-bar erp-list-filters"><ElInput v-model="search" class="schedule-search" :prefix-icon="Search" clearable placeholder="搜索任务单号、排产单号、产品、颜色" @keyup.enter="apply" @clear="apply" /><div class="plan-date-filter"><span>{{ config.date.replace('日期', '时间') }}</span><ElDatePicker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" popper-class="schedule-date-popper" @change="apply" /></div><div class="erp-list-filter-actions"><ElButton class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</ElButton><ElButton class="erp-button-motion" @click="search=''; dateRange=[]; apply()">重置</ElButton><ElButton class="erp-button-motion" type="primary" @click="apply">应用筛选</ElButton></div></div>
    <ElAlert v-if="route.query.schedule_id" class="plan-context" type="info" :closable="false" show-icon title="已从主计划带入筛选上下文"><ElButton link type="primary" @click="router.replace({ path: route.path })">清除筛选</ElButton></ElAlert>
    <ElAlert v-if="errorMessage" type="error" :title="errorMessage" show-icon :closable="false"><ElButton class="erp-button-motion" @click="load">重试</ElButton></ElAlert>
    <ElAlert v-else-if="wageStatusError" type="warning" :title="wageStatusError" show-icon :closable="false"><ElButton class="erp-button-motion" @click="load">重试</ElButton></ElAlert>
    </section>
    <section class="erp-list-data">
    <ElTabs v-if="availablePlanTabs.length" class="internal-plan-tabs erp-list-tabs" :model-value="activePlanName" :before-leave="changePlan">
      <ElTabPane v-for="tab in availablePlanTabs" :key="tab.routeName" :name="tab.routeName" :label="tab.label" />
    </ElTabs>
    <div class="schedule-table-card erp-list-table-frame"><ElTable height="100%" v-loading="loading" :data="tasks" border row-key="id" empty-text="暂无符合条件的任务">
      <ElTableColumn label="生产任务单号" width="170"><template #default="{ row }"><span class="plan-text-cell">{{ row.taskNumber }}</span></template></ElTableColumn>
      <ElTableColumn label="排产单号" width="170"><template #default="{ row }"><span class="plan-text-cell">{{ row.schedules }}</span></template></ElTableColumn>
      <ElTableColumn label="产品名称" min-width="190"><template #default="{ row }"><span class="plan-text-cell">{{ row.products }}</span></template></ElTableColumn>
      <ElTableColumn label="规格" min-width="150"><template #default="{ row }"><span class="plan-text-cell">{{ row.specifications }}</span></template></ElTableColumn>
      <ElTableColumn label="颜色 / 材质" min-width="210"><template #default="{ row }: { row: WorkshopPlanTask }">
        <ElTooltip :trigger="['hover', 'focus']" :show-after="250" placement="right" :fallback-placements="['left', 'bottom', 'top']" popper-class="product-details-popper">
          <template #content><ProductDetailsTable :products="row.colorMaterials" color-material-only show-quantity /></template>
          <ProductListSummary :label="row.colorMaterialLabel" :count="row.members.length" tabindex="0" />
        </ElTooltip>
      </template></ElTableColumn>
      <ElTableColumn label="排产数量" width="120"><template #default="{ row }">{{ row.quantity }}</template></ElTableColumn>
      <ElTableColumn label="厂内工艺" min-width="150"><template #default="{ row }"><ElTag class="plan-craft-tag erp-list-tag" :class="({ METAL: 'erp-list-tag--success', CUTTING: 'erp-list-tag--info', SEWING: 'erp-list-tag--brand', ASSEMBLY: 'erp-list-tag--warning' })[config.category]" effect="dark">{{ row.crafts }}</ElTag></template></ElTableColumn>
      <ElTableColumn prop="date" :label="config.date" width="160" />
      <ElTableColumn label="作业状态" width="112"><template #default="{ row }: { row: WorkshopPlanTask }"><span class="plan-status-tag erp-list-tag" :class="taskTone(row, jobStatusTone)">{{ compactValues(row.members.map(jobStatusLabel)) }}</span></template></ElTableColumn>
      <ElTableColumn label="完成进度" width="108" align="center"><template #default="{ row }: { row: WorkshopPlanTask }">{{ taskProgress(row) }}</template></ElTableColumn>
      <ElTableColumn label="预计工价" width="110" align="right"><template #default="{ row }">{{ taskWage(row) }}</template></ElTableColumn>
      <ElTableColumn label="工价状态" width="120"><template #default="{ row }: { row: WorkshopPlanTask }"><span class="plan-status-tag erp-list-tag" :class="taskTone(row, wageStatusTone)">{{ compactValues(row.members.map(wageStatusLabel)) }}</span></template></ElTableColumn>
      <ElTableColumn label="操作" width="100" fixed="right"><template #default="{ row: task }">
        <WorkshopPlanTaskActions :task="task" :actions="actionsForTask(task)" :ready="task.members.some((row: ScheduleItem) => !!wageStatus(row)?.craft_id)" />
      </template></ElTableColumn>
    </ElTable></div>
    <footer class="schedule-pagination erp-list-footer"><span>共 {{ total }} 单</span><ElPagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="sizes, prev, pager, next" @current-change="load" @size-change="page = 1; load()" /></footer>
    </section>
    <EmployeeAssignmentsDialog v-if="assignmentsOpen && canViewWorkReport && owned.isCurrent()"
      v-model="assignmentsOpen" :category="config.category" :plan-categories="planCategories ?? []" />
    <WageSchemeDetailDialog v-model="wageDetailVisible" :scheme-id="wageDetailSchemeId" />
    <AssemblyFinishedReceiptDialog v-if="finishedReceiptPlanId" :key="finishedReceiptPlanId"
      :schedule-product-id="finishedReceiptPlanId" @closed="closeFinishedReceipt" />
  </section>
</template>

<style lang="scss">@use '@/styles/productionScheduling.scss';</style>
<style scoped lang="scss">
 .workshop-plan-list .plan-text-cell {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
