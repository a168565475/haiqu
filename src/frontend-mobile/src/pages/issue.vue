<script setup lang="ts">
import { focusNextQuantity } from '@/utils/quantityInputFocus'
import { useAssemblySetCounts } from '@/utils/useAssemblySetCounts'
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import type { RouteLocationNormalized } from 'vue-router'
import { Button as VanButton, Field as VanField, Loading as VanLoading, Icon as VanIcon, Popup as VanPopup, Picker as VanPicker, PickerGroup as VanPickerGroup, DatePicker as VanDatePicker, TimePicker as VanTimePicker, showConfirmDialog, showDialog } from 'vant'
import type { PickerConfirmEventParams, PickerOption } from 'vant'
import 'vant/es/popup/style'
import 'vant/es/field/style'
import 'vant/es/picker-group/style'
import 'vant/es/date-picker/style'
import 'vant/es/time-picker/style'
import WorkPage from '@/components/WorkPage.vue'
import IssueMaterialPicker from '@/components/IssueMaterialPicker.vue'
import IssueMaterialCard from '@/components/IssueMaterialCard.vue'
import { useAuthStore } from '@/stores/auth'
import { productQuantities } from '@/utils/planDisplay'
import { errorMessage } from '@/utils/errors'
import { createRequestId } from '@/utils/requestId'
import {
  assemblySection, assemblySections, buildIssueLines, estimateIssueQuantity, issueOrderOverages, omittedQuantity, quantityText,
  restoreIssueQuantities, restoreIssueSources, selectedQuantityError, uniqueIssueColor, validSetCount,
} from '@/utils/materialQuantities'
import { createMaterialIssue, fetchMaterialIssue, fetchMaterialIssueOptions, fetchMaterialIssueProducts, fetchMaterialRequirements, submitMaterialIssue, updateMaterialIssue } from '@/api/materialIssues'
import { isTaskIssueScope, taskIssueLabels } from '@/types/materialIssue'
import type { IssueWritePayload, MaterialIssue, MaterialIssueOptions, MaterialIssueProduct, MaterialIssueSourceKind, MaterialRequirement, MaterialRequirementResponse, TaskIssueScope, VersionedIssue } from '@/types/materialIssue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const query = (key: string) => typeof route.query[key] === 'string' ? route.query[key] as string : ''
const loading = ref(false)
const saving = ref(false)
const loadError = ref('')
const actionError = ref('')
const success = ref('')
const ready = ref(false)
const issue = ref<MaterialIssue | null>(null)
const taskScope = computed<TaskIssueScope | undefined>(() => {
  const scope = issue.value ? issue.value.issue_scope : query('issue_scope')
    || (query('assembly_tubes') === '1' && query('plan_category') === 'ASSEMBLY' ? 'TASK_ASSEMBLY' : undefined)
  return isTaskIssueScope(scope) ? scope : undefined
})
const taskPackaging = computed(() => taskScope.value === 'TASK_PACKAGING')
const taskAssembly = computed(() => taskScope.value === 'TASK_ASSEMBLY')
const taskMetal = computed(() => taskScope.value === 'TASK_METAL')
const taskCutting = computed(() => taskScope.value === 'TASK_CUTTING')
const taskScoped = computed(() => Boolean(taskScope.value))
const taskWithSemi = computed(() => taskScope.value === 'TASK_SEWING' || taskScope.value === 'TASK_ASSEMBLY')
const persistedId = ref('')
const etag = ref('')
const options = ref<MaterialIssueOptions>({ production_tasks: [], workshops: [], recipients: [] })
const product = ref<MaterialIssueProduct | null>(null)
const taskProducts = ref<MaterialIssueProduct[]>([])
const quantities = computed(() => productQuantities(taskProducts.value))
const sewingColorId = ref('')
const referenceColorId = computed(() => taskAssembly.value ? assembly.rawColor : sewingColorId.value)
const commonOrderUnit = computed(() => product.value?.unit || (quantities.value.length === 1 ? quantities.value[0]?.unit : ''))
const orderUnit = computed(() => taskProducts.value.find(item => item.id === referenceColorId.value)?.unit || commonOrderUnit.value)
const sewnOrderUnit = computed(() => taskProducts.value.find(item => item.id === assembly.color)?.unit || commonOrderUnit.value)
const requirements = ref<MaterialRequirement[]>([])
const referenceColor = computed(() => requirements.value.flatMap(row => row.product_color_options ?? [])
  .find(option => option.id === referenceColorId.value)?.label)
const blockers = ref<MaterialRequirementResponse['blockers']>([])
const selected = reactive<Record<string, string>>({})
const showMaterialPicker = ref(false)
const referenceSets = ref('')
const sources = reactive<Record<string, MaterialIssueSourceKind>>({})
const skipped = reactive(new Map<string, { quantity: string; source?: MaterialIssueSourceKind }>())
const context = reactive({ production_task_id: '', product_line_id: '', workshop_id: '' })
const recipientId = ref('')
const remark = ref('')
const issueAt = ref('')
const showIssueTime = ref(false)
const showRecipient = ref(false)
const pickerRecipient = ref<string[]>([])
const pickerTab = ref(0)
const pickerDate = ref<string[]>([])
const pickerTime = ref<string[]>([])
const createAttempt = ref<IssueWritePayload | null>(null)
const createUncertain = ref(false)
const needsReload = ref(false)
let requestId = createRequestId()
let savedContent = ''
let generation = 0
let active = true
let keepingDraftRoute = false
const submitted = computed(() => issue.value && ['PENDING_REVIEW', 'ISSUED'].includes(issue.value.status))
const canChange = computed(() => auth.hasPermission('material_issues.change_materialissue'))
const canSubmit = computed(() => auth.hasPermission('material_issues.submit_materialissue'))
const canCreate = computed(() => auth.hasPermission('material_issues.add_materialissue'))
const fieldsLocked = computed(() => saving.value || createUncertain.value || Boolean(persistedId.value && !canChange.value))
watch(fieldsLocked, locked => { if (locked) { showIssueTime.value = false; showRecipient.value = false } })
const canPickMaterials = computed(() => !fieldsLocked.value && (persistedId.value ? canChange.value : canCreate.value))
watch(canPickMaterials, allowed => { if (!allowed) showMaterialPicker.value = false })
const recipients = computed(() => options.value.recipients.filter(item => item.workshop_id === context.workshop_id))
const recipientColumns = computed(() => recipients.value.map(person => ({ text: person.name, value: person.id })))
const recipientName = computed(() => recipients.value.find(person => person.id === recipientId.value)?.name || '请选择领料人')
const taskNumber = computed(() => issue.value?.production_task?.task_number
  || options.value.production_tasks.find(item => item.id === context.production_task_id)?.task_number || '')
const workshopName = computed(() => issue.value?.workshop?.name
  || options.value.workshops.find(item => item.id === context.workshop_id)?.name || '')
const pipeInRoots = computed(() => !taskPackaging.value && workshopName.value === '金工车间')
const planCategory = computed(() => issue.value ? issue.value.plan_category || '' : query('plan_category'))
const usesSets = computed(() => ['SEWING', 'ASSEMBLY'].includes(planCategory.value))
const setCountError = computed(() => referenceSets.value && !validSetCount(referenceSets.value) ? '请输入 1 至 2147483647 的整数。' : '')
const isChecked = (row: MaterialRequirement) => row.requirement_id in selected
const selectedRows = computed(() => requirements.value.filter(isChecked))
const assembly = useAssemblySetCounts(computed(() => taskAssembly.value ? selectedRows.value : []), selected, referenceSets)
function focusBelow(event: KeyboardEvent) {
  const fromSewingCount = event.target instanceof HTMLInputElement && event.target.matches('.sewn-count input')
  focusNextQuantity(event, fromSewingCount ? '.sewn-count input, .is-current-color .request-field input' : undefined)
}
async function chooseAssemblyColor(event: Event) {
  const select = event.target as HTMLSelectElement
  assembly.chosenColor = select.value
  await nextTick()
  const input = select.parentElement?.querySelector('input')
  input?.focus()
  input?.select()
}
const displayedRows = computed(() => requirements.value.filter(row => isChecked(row) || skipped.has(row.requirement_id)))
const displayedSections = computed(() => taskScope.value === 'TASK_ASSEMBLY'
  ? assemblySections(displayedRows.value)
  : [{ key: 'ALL', label: '', rows: displayedRows.value }])
function skipMaterial(id: string) {
  if (!canPickMaterials.value || !(id in selected)) return
  skipped.set(id, { quantity: selected[id]!, source: sources[id] })
  delete selected[id]
  delete sources[id]
}
function undoSkip(id: string) {
  const saved = skipped.get(id)
  if (!canPickMaterials.value || !saved) return
  selected[id] = saved.quantity
  if (saved.source) sources[id] = saved.source
  skipped.delete(id)
}
function confirmMaterials(ids: Set<string>, colorId: string) {
  if (!canPickMaterials.value) return
  if (taskScope.value === 'TASK_ASSEMBLY') {
    colorId = uniqueIssueColor(requirements.value.filter(row => assemblySection(row) === 'RAW' && ids.has(row.requirement_id)))
  } else {
    if (sewingColorId.value && sewingColorId.value !== colorId) referenceSets.value = ''
    sewingColorId.value = colorId
  }
  for (const row of requirements.value) {
    const id = row.requirement_id
    if (!ids.has(id)) {
      delete selected[id]
      delete sources[id]
    } else if (!isChecked(row)) {
      skipped.delete(id)
      const semi = taskAssembly.value && row.line_type === 'SEMI'
      const sets = semi ? String(assembly.countFor(row) ?? '') : referenceSets.value
      selected[id] = usesSets.value && row.section_code !== 'PACKAGING'
        ? estimateIssueQuantity(row, sets, semi ? row.product_color_option?.id : colorId) ?? '' : ''
    }
  }
}
function changeReferenceSets(value: string) {
  referenceSets.value = value
  if (!validSetCount(value)) return
  for (const row of taskAssembly.value ? assembly.raw : selectedRows.value) {
    const estimate = estimateIssueQuantity(row, value, referenceColorId.value)
    if (estimate !== null) selected[row.requirement_id] = estimate
  }
}
const returnReason = computed(() => [...(issue.value?.audit_events || [])].reverse().find(event => event.action === 'RETURNED')?.reason)
const currentDateTime = (value?: string | null) => {
  const date = value ? new Date(value) : new Date()
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date).replace(' ', 'T')
}
// 保留已有单据年份，避免组件默认十年窗口把历史时间截断；提交仍沿用北京时间。
const pickerYear = computed(() => Number((issueAt.value || currentDateTime()).slice(0, 4)))
const minPickerDate = computed(() => new Date(Math.min(Number(currentDateTime().slice(0, 4)) - 10, pickerYear.value), 0, 1))
const maxPickerDate = computed(() => new Date(Math.max(Number(currentDateTime().slice(0, 4)) + 10, pickerYear.value), 11, 31))
function openIssueTime() {
  if (fieldsLocked.value) return
  const [date, time] = (issueAt.value || currentDateTime()).split('T')
  pickerDate.value = date!.split('-')
  pickerTime.value = time!.split(':')
  pickerTab.value = 0
  showIssueTime.value = true
}
function confirmIssueTime(values: PickerConfirmEventParams[]) {
  if (fieldsLocked.value) return
  issueAt.value = `${values[0]!.selectedValues.join('-')}T${values[1]!.selectedValues.join(':')}`
  showIssueTime.value = false
}
function formatPickerOption(type: string, option: PickerOption) {
  const labels: Record<string, string> = { year: '年', month: '月', day: '日', hour: '时', minute: '分' }
  return { ...option, text: `${option.text}${labels[type] || ''}` }
}
const rowError = (row: MaterialRequirement) => selectedQuantityError(selected[row.requirement_id] || '', row, requirements.value, selected, sources, pipeInRoots.value, usesSets.value, true)
const hasRawBlocker = computed(() => {
  const rows = selectedRows.value.filter(row => row.line_type === 'RAW' && !omittedQuantity(selected[row.requirement_id]))
  if (!rows.length) return false
  return blockers.value.some(item => {
    if (item.excluded_from_issue || item.section_code === 'SEMI') return false
    if (!taskAssembly.value || !item.section_code) return true
    // 装配中的包材按整单核算，来源异常只影响本次所领的对应组。
    const group = item.section_code === 'PACKAGING' ? 'PACKAGING' : 'RAW'
    return rows.some(row => assemblySection(row) === group)
  })
})
const onlyExcludedMaterials = computed(() => blockers.value.every(item => item.excluded_from_issue))
const recordQuery = () => ({ ...route.query, ...issueContext(), ...(persistedId.value ? { issue_id: persistedId.value } : {}) })
function openRecords() { void router.push({ path: '/issue-records', query: recordQuery() }) }
function openRecipient() {
  if (fieldsLocked.value || !recipients.value.length) return
  pickerRecipient.value = recipientId.value ? [recipientId.value] : []
  showRecipient.value = true
}
function confirmRecipient({ selectedValues }: PickerConfirmEventParams) {
  if (fieldsLocked.value) return
  const person = recipients.value.find(item => item.id === selectedValues[0])
  if (person) recipientId.value = person.id
  else actionError.value = '该领料人已不可用，请重新选择。'
  showRecipient.value = false
}

function issueContext() {
  if (taskScope.value) return { production_task_id: context.production_task_id, workshop_id: context.workshop_id, issue_scope: taskScope.value }
  return { ...context }
}
function writePayload(): IssueWritePayload {
  if (!recipientId.value || !recipients.value.some(item => item.id === recipientId.value)) throw new Error('请选择当前车间有效的领料人。')
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(issueAt.value)) throw new Error('请填写领料时间。')
  if (usesSets.value && setCountError.value) throw new Error(setCountError.value)
  if (taskAssembly.value && assembly.error) throw new Error(assembly.error)
  if (usesSets.value) {
    const missing = requirements.value.find(row => isChecked(row) && omittedQuantity(selected[row.requirement_id]))
    if (missing) throw new Error(`请为已选的${missing.material_name}填写大于 0 的申请数量。`)
  }
  const lines = buildIssueLines(requirements.value, selected, sources, pipeInRoots.value, usesSets.value)
  if (!lines.length) throw new Error('请至少填写一项大于 0 的申请数量。')
  if (hasRawBlocker.value) {
    throw new Error('当前原材料需求存在未解析项，请先核对页面提示。')
  }
  return { ...issueContext(), recipient_workshop_employee_id: recipientId.value, issue_at: `${issueAt.value}:00+08:00`, remark: remark.value,
    ...(usesSets.value ? { reference_set_count: referenceSets.value ? Number(referenceSets.value) : null } : {}),
    ...(taskAssembly.value ? { assembly_set_counts: assembly.payload } : {}), lines }
}
function readRequirements() {
  return fetchMaterialRequirements({ ...issueContext(), issue_id: persistedId.value || undefined, plan_category: query('plan_category') || undefined })
}
async function checkedPayload(run: number) {
  const latest = await readRequirements()
  if (!active || run !== generation) return null
  const ids = new Set(latest.items.map(row => row.requirement_id))
  if (Object.entries(selected).some(([id, value]) => (usesSets.value || !omittedQuantity(value)) && !ids.has(id))) {
    throw new Error('已选物料的领料范围有变，请刷新页面后重新核对。')
  }
  taskProducts.value = latest.products ?? []
  requirements.value = latest.items
  blockers.value = latest.blockers
  const payload = writePayload()
  const overages = issueOrderOverages(latest.items, selected, pipeInRoots.value)
  if (overages.length) {
    try {
      await showConfirmDialog({ title: taskScoped.value && !taskPackaging.value ? '领料超出本任务需求' : '领料超出本产品需求', message: overages.join('\n\n'), messageAlign: 'left',
        confirmButtonText: '确认提交', cancelButtonText: '返回修改' })
    } catch (reason) { if (reason === 'cancel' || reason === 'close') return null; throw reason }
  }
  return active && run === generation ? payload : null
}
function remember(result: VersionedIssue) {
  persistedId.value = result.data.id
  etag.value = result.etag
  issue.value = result.data
}
async function keepDraftRoute() {
  if (query('issue_id') !== persistedId.value) {
    keepingDraftRoute = true
    try { await router.replace({ path: '/issue', query: { ...route.query, ...context, issue_id: persistedId.value } }) }
    finally { keepingDraftRoute = false }
  }
}
async function initialize() {
  const run = ++generation
  ready.value = false
  showMaterialPicker.value = false
  showIssueTime.value = false
  showRecipient.value = false
  loading.value = true
  loadError.value = ''; actionError.value = ''; success.value = ''
  taskProducts.value = []
  issue.value = null; product.value = null; requirements.value = []; blockers.value = []
  referenceSets.value = ''
  sewingColorId.value = ''
  persistedId.value = ''; etag.value = ''; savedContent = ''
  createAttempt.value = null; createUncertain.value = false; needsReload.value = false; requestId = createRequestId()
  Object.keys(selected).forEach(key => delete selected[key])
  Object.keys(sources).forEach(key => delete sources[key])
  skipped.clear()
  try {
    const id = query('issue_id')
    let originalIssue: MaterialIssue | undefined
    if (id) {
      const result = await fetchMaterialIssue(id)
      if (!active || run !== generation) return
      remember(result)
      originalIssue = result.data
      if (!result.data.production_task || (!taskScoped.value && !result.data.product) || !result.data.workshop) throw new Error('原申请缺少生产单、产品或车间，请在 ERP 核对。')
      Object.assign(context, { production_task_id: result.data.production_task.id, product_line_id: result.data.product?.id || '', workshop_id: result.data.workshop.id })
      for (const key of ['production_task_id', 'product_line_id', 'workshop_id'] as const) {
        if (query(key) && query(key) !== context[key]) throw new Error('领料单与当前生产单、产品或车间不一致，请返回列表重新进入。')
      }
      product.value = result.data.product
      recipientId.value = result.data.recipient?.id || ''
      issueAt.value = currentDateTime(result.data.issue_at)
      remark.value = result.data.remark
      referenceSets.value = String(result.data.reference_set_count ?? '')
      if (submitted.value) return
    } else if (taskScoped.value) {
      // 旧包材新建链接回到装配领料，已保存的包材单仍按原单读写。
      if (taskPackaging.value) {
        const production_task_id = query('production_task_id')
        const workshop_id = query('workshop_id')
        await router.replace(production_task_id && workshop_id
          ? { path: '/issue', query: { production_task_id, workshop_id, plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' } }
          : { path: '/production-issue', query: { plan_category: 'ASSEMBLY' } })
        return
      }
      if (taskWithSemi.value && (!query('production_task_id') || !query('workshop_id') || taskScope.value !== `TASK_${planCategory.value}`)) {
        throw new Error('领料范围不匹配，请从车缝或装配计划重新进入。')
      }
      if (taskCutting.value && (!query('production_task_id') || !query('workshop_id'))) throw new Error('请从裁剪计划选择生产任务和车间。')
      if (taskMetal.value && (!query('production_task_id') || !query('workshop_id'))) throw new Error('请选择生产任务和金工车间。')
      Object.assign(context, { production_task_id: query('production_task_id'), product_line_id: '', workshop_id: query('workshop_id') })
      recipientId.value = ''; issueAt.value = currentDateTime(); remark.value = ''
    } else {
      const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
      const keys = ['production_task_id', 'product_line_id', 'workshop_id', 'schedule_product_id']
      if (keys.some(key => !uuid.test(query(key))) || !['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY'].includes(query('plan_category'))) {
        throw new Error('领料入口信息不完整，请从生产任务列表选择产品和车间后进入。')
      }
      Object.assign(context, { production_task_id: query('production_task_id'), product_line_id: query('product_line_id'), workshop_id: query('workshop_id') })
      recipientId.value = ''; issueAt.value = currentDateTime(); remark.value = ''
    }
    const needsProduct = !taskScoped.value
    const [loadedOptions, products, data] = await Promise.all([
      taskPackaging.value ? fetchMaterialIssueOptions(context.production_task_id, 'TASK_PACKAGING') : fetchMaterialIssueOptions(context.production_task_id),
      needsProduct ? fetchMaterialIssueProducts(context.production_task_id) : [],
      readRequirements(),
    ])
    if (!active || run !== generation) return
    options.value = loadedOptions
    product.value = product.value || products.find(item => item.id === context.product_line_id) || null
    if ((needsProduct && !product.value) || !loadedOptions.workshops.some(item => item.id === context.workshop_id)) throw new Error('产品或车间已不可用，请返回任务列表刷新。')
    if (!id && !loadedOptions.production_tasks.some(item => item.id === context.production_task_id)) throw new Error('生产单当前不可领料，请返回任务列表刷新。')
    taskProducts.value = data.products ?? []
    requirements.value = data.items
    blockers.value = data.blockers
    if (originalIssue) {
      Object.assign(selected, restoreIssueQuantities(originalIssue.lines, data.items, pipeInRoots.value))
      Object.assign(sources, restoreIssueSources(originalIssue.lines, data.items))
      if (taskAssembly.value) assembly.restore(originalIssue)
      else sewingColorId.value = uniqueIssueColor(selectedRows.value)
    }
    if (!originalIssue) {
      recipientId.value = recipients.value.find(person => person.id === auth.user?.employee?.id)?.id || ''
    } else if (!recipientId.value && recipients.value.length === 1) {
      recipientId.value = recipients.value[0]!.id
    }
    if (originalIssue) {
      // 旧数量可能已超出现有库存，仍须允许加载并调低，不能在这里执行提交校验。
      savedContent = JSON.stringify({ ...issueContext(), recipient_workshop_employee_id: recipientId.value, issue_at: `${issueAt.value}:00+08:00`, remark: remark.value,
        ...(usesSets.value ? { reference_set_count: referenceSets.value ? Number(referenceSets.value) : null } : {}),
        ...(taskAssembly.value ? { assembly_set_counts: assembly.payload } : {}),
        lines: originalIssue.lines.map(line => ({ requirement_id: line.requirement_id, requested_quantity: quantityText(line.requested_quantity),
          ...(line.source_kind === 'CUTTING_DIRECT' ? { source_kind: line.source_kind } : {}) })) })
    }
    ready.value = true
    showMaterialPicker.value = !id && canPickMaterials.value
      && (!(taskCutting.value || taskWithSemi.value) || requirements.value.length > 0)
  } catch (error) {
    if (active && run === generation) loadError.value = errorMessage(error, '领料数据加载失败，请重试。')
  } finally { if (active && run === generation) loading.value = false }
}

async function save() {
  if (!ready.value || saving.value || submitted.value || !canSubmit.value || needsReload.value) return
  actionError.value = ''
  const run = generation
  saving.value = true
  try {
    const recovery = createUncertain.value ? createAttempt.value : null
    const payload = recovery || await checkedPayload(run)
    if (!payload) return
    if (!persistedId.value) {
      if (!canCreate.value) throw new Error('当前账号没有新建领料申请权限。')
      createAttempt.value ||= { ...payload, ...(taskScoped.value ? {} : { schedule_product_id: query('schedule_product_id'), plan_category: query('plan_category') }), client_request_id: requestId }
      let created: VersionedIssue
      try { created = await createMaterialIssue(createAttempt.value) }
      catch (error) {
        const definiteRejection = isAxiosError(error) && [400, 401, 403, 404, 422].includes(error.response?.status || 0)
        createUncertain.value = !definiteRejection
        if (definiteRejection) { createAttempt.value = null; requestId = createRequestId() }
        throw error
      }
      if (!active || run !== generation) return
      remember(created)
      const { client_request_id, schedule_product_id, plan_category, ...savedPayload } = payload
      savedContent = JSON.stringify(savedPayload)
      createAttempt.value = null; createUncertain.value = false
      await keepDraftRoute()
    } else if (JSON.stringify(payload) !== savedContent) {
      if (!canChange.value) throw new Error('当前账号没有修改该领料申请的权限。')
      const updated = await updateMaterialIssue(persistedId.value, payload, etag.value)
      if (!active || run !== generation) return
      remember(updated); savedContent = JSON.stringify(payload)
    }
    if (submitted.value) {
      success.value = issue.value?.status === 'ISSUED' ? '这张申请已由仓库确认发料。' : '已核对，这张申请正在等待仓库发料。'
      return
    }
    // 找回结果不明的原单必须重放原请求。若找回草稿，提交前再按原单号核对需求。
    if (recovery && !await checkedPayload(run)) return
    const result = await submitMaterialIssue(persistedId.value, etag.value, latest => {
      if (active && run === generation) {
        if (['DRAFT', 'RETURNED'].includes(latest.data.status) && latest.etag !== etag.value) needsReload.value = true
        remember(latest)
      }
    })
    if (!active || run !== generation) return
    remember(result)
    success.value = result.data.status === 'ISSUED' ? '申请已提交，仓库已确认发料。' : '申请已提交，等待仓库发料。'
  } catch (error) {
    if (active && run === generation) {
      if (persistedId.value && isAxiosError(error) && [409, 412].includes(error.response?.status || 0)) needsReload.value = true
      actionError.value = errorMessage(error, '提交未完成，请核对后重试。')
    }
  } finally { if (active && run === generation) saving.value = false }
}

async function allowLeave(to: RouteLocationNormalized) {
  // 身份失效必须允许登录跳转；内部补入草稿单号也不能被提交锁挡住。
  if (to.path === '/login' || keepingDraftRoute && to.path === '/issue' && to.query.issue_id === persistedId.value) return true
  if (saving.value || createUncertain.value) {
    await showDialog({ title: '请先核对本次申请', message: '本次领料保存结果尚未确认，请留在当前页面继续核对，避免重复申请。', confirmButtonText: '继续核对' })
    return false
  }
  return true
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (saving.value || createUncertain.value) { event.preventDefault(); event.returnValue = '' }
}
onBeforeRouteLeave(allowLeave)
onBeforeRouteUpdate(allowLeave)
window.addEventListener('beforeunload', beforeUnload)
watch(() => route.fullPath, () => {
  // 创建后仅补入已保存单号，保持本轮表单和提交状态。
  if (persistedId.value && query('issue_id') === persistedId.value
    && ['production_task_id', 'product_line_id', 'workshop_id'].every(key => query(key) === context[key as keyof typeof context])) return
  void initialize()
}, { immediate: true })
onBeforeUnmount(() => { active = false; generation += 1; window.removeEventListener('beforeunload', beforeUnload) })
</script>

<template>
  <WorkPage class="issue-work-page" title="申请领料" :subtitle="taskNumber" section="issue" back-to="/production-issue">
    <div class="page-stack issue-page" @keydown.down.enter="focusBelow">
      <div v-if="loading" class="section-card loading-panel"><VanLoading vertical>正在读取领料材料</VanLoading></div>
      <div v-else-if="loadError" class="error-panel" role="alert"><p>{{ loadError }}</p><VanButton block @click="initialize">重新加载</VanButton></div>
      <template v-else>
        <section v-if="taskScoped" class="section-card"><h2>{{ taskMetal ? '整单管材领料' : taskScope && !taskPackaging ? taskIssueLabels[taskScope] : '整单包材领料' }}</h2><p>{{ taskNumber }} · {{ workshopName }}</p>
          <p v-if="quantities.length" class="muted">订单数量 {{ quantities.map(q => q.quantity + ' ' + q.unit).join(' / ') }}</p>
          <button type="button" class="action-link" @click="openRecords">查看领料记录</button>
        </section>
        <details v-else :key="context.product_line_id" class="section-card product-card">
          <summary class="product-summary">
            <span class="product-brief"><strong>{{ product?.product_name || '生产产品' }}</strong><span>{{ workshopName }}</span></span>
            <span class="product-toggle">产品详情<VanIcon name="arrow-down" aria-hidden="true" /></span>
          </summary>
          <div class="product-details">
            <p class="muted">{{ product?.product_number }} · {{ product?.specification_display || product?.specification || '规格未记录' }}</p>
            <div class="summary-grid product-facts"><span>生产单 <b>{{ taskNumber || '—' }}</b></span><span>领料车间 <b>{{ workshopName || '—' }}</b></span></div>
            <p v-if="product?.quantity" class="muted">生产数量 {{ quantityText(product.quantity) }} {{ product.unit }}</p>
            <button type="button" class="action-link" @click="openRecords">查看领料记录</button>
          </div>
        </details>
        <section v-if="submitted" class="section-card result-panel" role="status">
          <h2>{{ issue?.status === 'ISSUED' ? '仓库已发料' : '等待仓库发料' }}</h2>
          <p>{{ success || '该申请已提交，可查看申请内容和最新发料状态。' }}</p><p>申请单号：{{ issue?.issue_number }}</p>
          <VanButton block type="primary" @click="openRecords">查看申请</VanButton>
        </section>
        <template v-else-if="ready">
          <div v-if="returnReason" class="error-panel" role="alert"><b>仓库退回原因</b><p>{{ returnReason }}</p></div>
          <div v-if="persistedId" class="section-card muted">已有申请 {{ issue?.issue_number }}，继续操作会更新这张申请。</div>
          <div v-if="createUncertain" class="error-panel" role="alert">保存结果尚未确认，已暂时锁定本次内容。请点“核对并继续提交”重试原请求，避免重复申请。</div>
          <section class="section-card issue-selection" aria-label="领料物料">
            <VanButton type="primary" size="small" aria-haspopup="dialog" :aria-expanded="showMaterialPicker"
              :disabled="!canPickMaterials" @click="showMaterialPicker = true">选择物料</VanButton>
            <VanField v-if="usesSets && (!taskAssembly || assembly.raw.length)" class="set-count-field" :class="{ 'assembly-raw': taskAssembly }" :model-value="referenceSets" type="text" inputmode="numeric" enterkeyhint="next"
              :label="taskAssembly ? '原材料按订单' : referenceColor ? referenceColor + ' · 按订单' : '按订单'" label-width="auto" placeholder="输入数量" :disabled="!canPickMaterials" :error-message="setCountError"
              @update:model-value="changeReferenceSets">
              <template v-if="orderUnit" #button>{{ orderUnit }}</template>
            </VanField>
          </section>
          <section class="section-card issue-fields" aria-label="领料信息">
            <button type="button" class="compact-field recipient-trigger" :disabled="fieldsLocked || !recipients.length" aria-haspopup="dialog" aria-label="选择领料人" @click="openRecipient">
              <span>领料人</span><span class="field-value">{{ recipientName }}<VanIcon name="arrow" aria-hidden="true" /></span>
            </button>
            <p v-if="!recipients.length" class="field-error">当前车间没有可用领料人，请在 ERP 核对员工配置。</p>
            <button type="button" class="compact-field time-trigger" :disabled="fieldsLocked" aria-haspopup="dialog" aria-label="选择领料时间（北京时间）" @click="openIssueTime">
              <span>领料时间</span><span class="field-value">{{ issueAt.replace('T', ' ') || '请选择' }}<VanIcon name="arrow" aria-hidden="true" /></span>
            </button>
          </section>
          <div v-if="blockers.length" class="error-panel" role="alert">
            <b>{{ onlyExcludedMaterials ? '以下材料暂不可领，其他材料可正常申请。' : '材料配置需要处理' }}</b>
            <p v-for="(blocker, index) in blockers" :key="index">{{ blocker.detail || '材料需求尚未解析，请在 ERP 核对。' }}</p>
          </div>
          <p v-if="!requirements.length" class="section-card">{{ taskMetal ? '当前任务没有可申请的管材。' : taskCutting ? '当前任务没有可申请的裁剪原材料。' : taskPackaging ? '当前任务和车间没有可申请的包材。' : taskWithSemi ? '当前任务和车间没有可申请的材料。' : '当前产品、车间没有可申请的材料。' }}</p>
          <template v-for="section in displayedSections" :key="section.key">
            <div v-if="section.label" class="issue-section-head" :data-section="section.key">
              <h2 class="issue-section-heading">{{ section.label }}</h2>
              <VanField v-if="section.key === 'PIPE' && assembly.hasPipe" class="set-count-field" :model-value="assembly.pipe"
                label="按订单" label-width="auto" aria-label="管材按订单" inputmode="numeric" enterkeyhint="next"
                placeholder="输入数量" :disabled="!canPickMaterials" :error-message="assembly.pipe && !validSetCount(assembly.pipe) ? assembly.error : ''"
                @update:model-value="assembly.change('PIPE', $event)">
                <template v-if="commonOrderUnit" #button>{{ commonOrderUnit }}</template>
              </VanField>
              <div v-else-if="section.key === 'SEWN_PART' && assembly.colors.size" class="sewn-count">
                <label for="issue-sewn-sets">按订单</label>
                <select aria-label="车缝填写颜色" :value="assembly.color" :disabled="!canPickMaterials" @change="chooseAssemblyColor">
                  <option v-for="[id, label] in assembly.colors" :key="id" :value="id">{{ label }}</option>
                </select>
                <VanField id="issue-sewn-sets" class="set-count-field" :model-value="assembly.sewingInput" inputmode="numeric" enterkeyhint="next"
                  aria-label="车缝按订单" placeholder="输入数量" :disabled="!canPickMaterials"
                  :error-message="assembly.sewingInput && !validSetCount(assembly.sewingInput) ? '请输入有效的正整数。' : ''"
                  @update:model-value="assembly.change('SEWN_PART', $event)">
                  <template v-if="sewnOrderUnit" #button>{{ sewnOrderUnit }}</template>
                </VanField>
              </div>
            </div>
            <IssueMaterialCard v-for="row in section.rows" :key="row.requirement_id"
              :task-assembly="taskAssembly"
              :class="{ 'is-current-color': assembly.color && row.product_color_option?.id === assembly.color }"
              :reference-color-id="taskAssembly && row.line_type === 'SEMI' ? row.product_color_option?.id : referenceColorId"
              :row="row" :quantity="selected[row.requirement_id] || ''" :error="rowError(row)" :disabled="!canPickMaterials"
              :skipped="skipped.has(row.requirement_id)" :direct="sources[row.requirement_id] === 'CUTTING_DIRECT'" :pipe-in-roots="pipeInRoots" :uses-sets="usesSets" :task-with-semi="taskWithSemi"
              @update:quantity="selected[row.requirement_id] = $event" @source="sources[row.requirement_id] = $event"
              @skip="skipMaterial(row.requirement_id)" @undo="undoSkip(row.requirement_id)" />
          </template>
          <section class="section-card remark-card"><VanField v-model="remark" type="textarea" label="备注" placeholder="有特殊要求再填写" maxlength="2000" autosize :disabled="fieldsLocked" /></section>
          <div v-if="actionError" class="error-panel" role="alert"><p>{{ actionError }}</p><p v-if="persistedId">申请 {{ issue?.issue_number }} 已保留，未显示成功前请勿重复新建。</p>
            <template v-if="needsReload"><p>申请或库存版本已经变化，请重新读取并核对数量后再提交。</p><VanButton block @click="initialize">重新读取并核对</VanButton></template>
          </div>
          <p v-if="!canSubmit || (!persistedId && !canCreate)" class="error-panel">当前账号没有提交领料申请的权限，请联系管理员。</p>
        </template>
      </template>
    </div>
    <IssueMaterialPicker :task-packaging="taskPackaging" :task-cutting="taskCutting" :task-with-semi="taskWithSemi" :task-sewing="taskScope === 'TASK_SEWING'" v-model:show="showMaterialPicker"
      :rows="requirements" :selected="selected" :reference-color-id="referenceColorId" :pipe-in-roots="pipeInRoots" @confirm="confirmMaterials" />
    <VanPopup v-model:show="showRecipient" position="bottom" round teleport="body" class="issue-picker-popup" close-on-popstate>
      <VanPicker v-model="pickerRecipient" title="选择领料人" :columns="recipientColumns" :visible-option-num="Math.min(5, recipients.length || 1)" @confirm="confirmRecipient" @cancel="showRecipient = false" />
    </VanPopup>
    <VanPopup v-model:show="showIssueTime" position="bottom" round teleport="body" class="issue-picker-popup" close-on-popstate>
      <VanPickerGroup v-model:active-tab="pickerTab" title="领料时间（北京时间）" :tabs="['日期', '时间']" next-step-text="选择时间" @confirm="confirmIssueTime" @cancel="showIssueTime = false">
        <VanDatePicker v-model="pickerDate" :min-date="minPickerDate" :max-date="maxPickerDate" :formatter="formatPickerOption" />
        <VanTimePicker v-model="pickerTime" :formatter="formatPickerOption" />
      </VanPickerGroup>
    </VanPopup>
    <template #footer>
      <div v-if="ready && !submitted" class="submit-bar"><span>已选 <b>{{ selectedRows.length }}</b> 项材料</span>
        <VanButton block type="primary" :loading="saving" :disabled="!canSubmit || (!persistedId && !canCreate) || !recipients.length || needsReload" @click="save">
          {{ createUncertain ? '核对并继续提交' : persistedId ? '继续提交此申请' : '提交领料申请' }}
        </VanButton>
      </div>
    </template>
  </WorkPage>
</template>

<style scoped>
.issue-work-page :deep(.van-nav-bar) { --van-nav-bar-height: 48px; }
.issue-work-page :deep(.work-header .van-nav-bar__title) { margin-right: 16px; }
.issue-work-page :deep(.work-heading) { display: flex; align-items: baseline; gap: 10px; }
.issue-work-page :deep(.work-heading h1) { font-size: 18px; }
.issue-work-page :deep(.work-heading p) { margin: 0; font-size: 12px; }
.issue-work-page :deep(.work-content) { padding: 10px 12px 160px; }
.issue-page { gap: 10px; color: var(--mobile-text); font-size: 16px; }
.issue-page p { margin: 8px 0; line-height: 1.6; overflow-wrap: anywhere; }
.issue-page .section-card { border-radius: 12px; background: var(--mobile-surface); }
.issue-section-head, .sewn-count { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.issue-section-head { flex-wrap: wrap; }
.issue-section-heading { margin: 4px 0 0; font-size: 16px; }
.issue-section-head .set-count-field { width: auto; min-width: 0; max-width: 210px; padding: 0; align-items: center; background: transparent; }
.sewn-count { flex: 1 1 240px; min-width: 0; max-width: 288px; }
.sewn-count > label { white-space: nowrap; font-size: 14px; }
.sewn-count select { min-width: 0; flex: 1; height: 40px; padding: 0 6px; font: inherit; border: 1px solid #9aafca; border-radius: 8px; color: var(--mobile-text); background: var(--mobile-surface); }
.sewn-count .set-count-field { flex: 0 1 120px; }
.issue-page .muted { color: var(--mobile-muted); }
.loading-panel { padding: 36px 16px; }
.issue-page .product-card { padding: 0 12px; }
.product-summary { display: flex; align-items: center; justify-content: space-between; min-height: 48px; gap: 12px; list-style: none; cursor: pointer; }
.product-summary::-webkit-details-marker { display: none; }
.product-brief { display: flex; flex-wrap: wrap; align-items: baseline; min-width: 0; gap: 2px 10px; padding-block: 8px; }
.product-brief strong { font-size: 16px; overflow-wrap: anywhere; }
.product-brief > span { color: var(--mobile-muted); font-size: 13px; }
.product-toggle { display: flex; align-items: center; flex-shrink: 0; gap: 4px; color: var(--mobile-primary); font-size: 13px; }
.product-card[open] .product-toggle .van-icon { transform: rotate(180deg); }
.product-details { padding-block: 4px 8px; border-top: 1px solid var(--mobile-border); }
.product-facts { gap: 12px; margin-top: 12px; }
.product-facts > span { display: flex; min-width: 0; flex-direction: column; gap: 4px; color: var(--mobile-muted); font-size: 14px; }
.product-facts b { color: var(--mobile-text); font-size: 16px; font-weight: 600; overflow-wrap: anywhere; }
.product-card .action-link { margin-top: 4px; padding-left: 0; color: var(--mobile-primary); }
.issue-page .issue-fields { padding: 0 12px; }
.compact-field { display: flex; width: 100%; align-items: center; justify-content: space-between; min-height: 48px; gap: 12px; margin: 0; border: 0; background: transparent; color: var(--mobile-text); font-size: 14px; }
.compact-field > span:first-child { flex-shrink: 0; }
.recipient-trigger, .time-trigger { padding: 0; cursor: pointer; }
.time-trigger { border-top: 1px solid var(--mobile-border); }
.field-value { display: flex; align-items: center; justify-content: flex-end; min-width: 0; gap: 6px; text-align: right; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.field-value .van-icon { flex-shrink: 0; color: var(--mobile-muted); }
.compact-field:disabled { color: var(--mobile-muted); cursor: default; }
.product-summary:focus-visible { outline: 2px solid var(--mobile-primary); outline-offset: 2px; }
.issue-picker-popup { width: min(100%, 640px); right: 0; left: 0; margin-inline: auto; }
.issue-page .issue-selection { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 8px 12px; }
.issue-selection .set-count-field { flex: 1 1 160px; align-items: center; width: auto; padding: 0; }
.set-count-field :deep(input) { width: 8em; max-width: 100%; min-height: 40px; padding: 0 8px; border: 1px solid #9aafca; border-radius: 8px; text-align: center; }
.issue-selection .assembly-raw { flex-basis: 210px; }
.issue-section-head :deep(.van-field__value), .assembly-raw :deep(.van-field__value) { min-width: 0; }
.issue-section-head .set-count-field :deep(input), .assembly-raw :deep(input) { min-width: 0; }
.set-count-field :deep(input:focus) { border-color: var(--mobile-primary); }
.field-error { color: var(--van-danger-color, #b42318); font-size: 14px; }
.remark-card :deep(.van-cell) { padding: 0; background: transparent; color: var(--mobile-text); font-size: 16px; }
.remark-card :deep(.van-field__control) { min-height: 48px; }
.submit-bar { display: grid; gap: 10px; }
.submit-bar > span { color: var(--mobile-muted); font-size: 14px; }
.submit-bar > span b { margin: 0 3px; color: var(--mobile-primary); font-size: 18px; }
.result-panel h2 { margin: 0 0 8px; color: var(--mobile-primary); font-size: 18px; }
.result-panel .van-button { margin-top: 16px; }
</style>
