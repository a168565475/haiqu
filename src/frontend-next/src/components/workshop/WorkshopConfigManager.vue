<script setup lang="ts">
import ActionSelectButton from '@/components/common/ActionSelectButton.vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { CopyDocument, Delete, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import {
  copyOperationScheme,
  createWorkshopConfig,
  deleteWorkshopEmployee,
  deleteWorkshopOperation,
  fetchWorkshopConfigDetail,
  fetchWorkshopConfigList,
  fetchWorkshopEmployeeOptions,
  updateWorkshopConfig,
} from '@/api/workshopConfig'
import { useAuthStore } from '@/stores/auth'
import type {
  Craft,
  CraftType,
  EditableResourceKind,
  Operation,
  OutsourcingCode,
  PlanCategory,
  RecordStatus,
  Workshop,
  WorkshopConfigInput,
  WorkshopConfigQuery,
  WorkshopConfigRecord,
  WorkshopEmployee,
  WorkshopEmployeeStatus,
  WorkshopOption,
} from '@/types/workshopConfig'

const props = defineProps<{
  kind: EditableResourceKind
  createDialogWidth?: number | string
  initialWorkshop?: string
  lockWorkshop?: boolean
  initialCraft?: string
  initialSchemeName?: string
  selectableSchemeNames?: readonly string[]
}>()
const emit = defineEmits<{
  saved: []
  'select-scheme': [name: string]
  'schemes-changed': []
}>()

const auth = useAuthStore()
const permissionModel = computed(() => ({
  employees: 'workshopemployee',
  crafts: 'craft',
  operations: 'operation',
})[props.kind])
const can = (action: 'view' | 'add' | 'change') => (
  auth.user?.is_superuser === true || auth.hasPermission(`workshop_config.${action}_${permissionModel.value}`)
)
const canView = computed(() => can('view'))
const canAdd = computed(() => props.kind !== 'employees' && can('add'))
const canChange = computed(() => can('change'))
const canChangeRow = (row: WorkshopConfigRecord) => canChange.value && (
  props.kind !== 'employees' || (row as WorkshopEmployee).can_edit === true
)
const metadata = computed(() => ({
  employees: { title: '车间员工管理', createLabel: '新增员工', search: '搜索姓名、角色或岗位' },
  crafts: { title: '工艺信息管理', createLabel: '新增工艺', search: '搜索工艺或车间' },
  operations: { title: '工序信息管理', createLabel: '新增工序', search: '搜索方案名称或工序' },
})[props.kind])

const rows = ref<WorkshopConfigRecord[]>([])
const employeeRows = computed(() => rows.value as WorkshopEmployee[])
const craftRows = computed(() => rows.value as Craft[])
const operationRows = computed(() => rows.value as Operation[])
const workshops = ref<WorkshopOption[]>([])
const editableEmployeeWorkshops = ref<WorkshopOption[]>([])
const crafts = ref<Craft[]>([])
const loading = ref(false)
const loadError = ref('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
let requestSequence = 0

const filters = reactive({
  keyword: '',
  status: props.kind === 'crafts' ? 'ACTIVE' : '',
  workshop: props.initialWorkshop || '',
  position: '',
  isSupervisor: '' as '' | boolean,
  craftType: '' as '' | CraftType,
  craft: props.initialCraft || '',
})
const operationCrafts = computed(() => crafts.value.filter(item => (
  item.status === 'ACTIVE' && (!filters.workshop || item.workshop === filters.workshop)
)))
const selectedOperationCraft = computed(() => operationCrafts.value.find(item => item.id === filters.craft))
const isTubeOperationView = computed(() => selectedOperationCraft.value?.name === '管材加工')
const canChooseScheme = computed(() => props.selectableSchemeNames !== undefined && filters.craft === props.initialCraft)
const isGroupedOperationView = computed(() => (
  canChooseScheme.value || ['CUTTING', 'SEWING', 'ASSEMBLY'].includes(selectedOperationCraft.value?.plan_category ?? '')
))
const isTagOperationView = computed(() => isTubeOperationView.value || isGroupedOperationView.value)
const statusFilter = computed({
  get: () => filters.status || (isTagOperationView.value ? 'ACTIVE' : ''),
  set: value => { filters.status = value },
})
const selectableSchemes = computed(() => new Set(
  canChooseScheme.value && statusFilter.value === 'ACTIVE' ? props.selectableSchemeNames : [],
))
const operationTagGroups = computed(() => {
  if (!isGroupedOperationView.value) return [{ name: '', operations: operationRows.value }]
  const groups = new Map<string, Operation[]>()
  for (const row of operationRows.value) {
    const group = groups.get(row.product_name)
    if (group) group.push(row)
    else groups.set(row.product_name, [row])
  }
  return Array.from(groups, ([name, operations]) => ({ name, operations }))
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
})
const operationTagRegion = ref<HTMLElement | null>(null)
const selectedSchemeName = computed(() => {
  if (!isGroupedOperationView.value || filters.craft !== props.initialCraft || !props.initialSchemeName) return undefined
  return operationTagGroups.value.find(group => group.name === props.initialSchemeName)?.name
})

watch(selectedSchemeName, name => {
  const region = operationTagRegion.value
  const card = name ? region?.querySelector<HTMLElement>('.operation-scheme-card--selected') : undefined
  if (!region || !card) return
  const viewport = region.getBoundingClientRect()
  const bounds = card.getBoundingClientRect()
  if (bounds.top < viewport.top || bounds.bottom > viewport.bottom) region.scrollTop += bounds.top - viewport.top
}, { flush: 'post' })

watch(() => filters.craft, () => {
  rows.value = []
  total.value = 0
})

const editorVisible = ref(false)
const saving = ref(false)
const editorMode = ref<'create' | 'edit'>('create')
const editingId = ref('')
const editingEtag = ref('')
const editingEmployee = ref<WorkshopEmployee | null>(null)
const form = reactive({
  name: '',
  employee: '',
  status: 'ACTIVE' as RecordStatus | WorkshopEmployeeStatus,
  workshop: '',
  position: '',
  isSupervisor: false,
  craftType: 'INTERNAL' as CraftType,
  planCategory: null as PlanCategory | null,
  outsourcingCode: null as OutsourcingCode | null,
  craft: '',
  productName: '',
})

const selectedFormCraft = computed(() => crafts.value.find((item) => item.id === form.craft) || null)
const isMetalCraft = (craft: Craft | null | undefined) => (
  craft?.workshop_name === '金工车间'
)
const editorWidth = computed(() => editorMode.value === 'create' ? props.createDialogWidth ?? 900 : 900)
const editorHeight = computed(() => ({ employees: 360, crafts: 670, operations: 700 })[props.kind])

function apiErrorMessage(error: unknown, fallback: string): string {
  const data = (error as { response?: { data?: { error?: { message?: string; field_errors?: Record<string, unknown> } } } })?.response?.data
  const fields = data?.error?.field_errors
  if (fields) {
    const first = Object.values(fields)[0]
    if (Array.isArray(first) && first.length) return String(first[0])
    if (first) return String(first)
  }
  return data?.error?.message || fallback
}

function formatDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value || '—'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(date).replaceAll('/', '-')
}

function employeeLabel(employee: WorkshopEmployee): string {
  if (!employee.employee) return `${employee.name}（待关联）`
  return employee.employee_name || employee.name
}

function buildQuery(): WorkshopConfigQuery {
  const query: WorkshopConfigQuery = {
    page: page.value,
    page_size: pageSize.value,
    q: filters.keyword.trim() || undefined,
    status: statusFilter.value || undefined,
  }
  query.workshop = filters.workshop || undefined
  if (props.kind === 'employees') {
    query.position = filters.position.trim() || undefined
    query.is_supervisor = filters.isSupervisor === '' ? undefined : filters.isSupervisor
  }
  if (props.kind === 'crafts') query.craft_type = filters.craftType || undefined
  if (props.kind === 'operations') {
    query.craft_type = 'INTERNAL'
    query.craft = filters.craft
  }
  return query
}

async function fetchAllConfigRows<T extends WorkshopConfigRecord>(kind: 'crafts' | 'operations', query: WorkshopConfigQuery) {
  const pageQuery = { ...query, page_size: 100 }
  const first = await fetchWorkshopConfigList<T>(kind, { ...pageQuery, page: 1 })
  const remaining = await Promise.all(Array.from({ length: first.meta.total_pages - 1 }, (_, index) => (
    fetchWorkshopConfigList<T>(kind, { ...pageQuery, page: index + 2 })
  )))
  return { ...first, data: [first, ...remaining].flatMap(result => result.data) }
}

async function loadList(): Promise<void> {
  const currentSequence = ++requestSequence
  loadError.value = ''
  if (props.kind === 'operations') {
    const options = operationCrafts.value
    if (!options.some(item => item.id === filters.craft)) filters.craft = options[0]?.id || ''
    if (!filters.craft) {
      rows.value = []
      total.value = 0
      loading.value = false
      return
    }
  }
  loading.value = true
  try {
    const query = buildQuery()
    const response = isTagOperationView.value
      ? await fetchAllConfigRows<Operation>('operations', query)
      : await fetchWorkshopConfigList(props.kind, query)
    if (currentSequence !== requestSequence) return
    rows.value = response.data
    total.value = response.meta.total
  } catch (error) {
    if (currentSequence !== requestSequence) return
    rows.value = []
    total.value = 0
    loadError.value = apiErrorMessage(error, `${metadata.value.title}加载失败，请稍后重试。`)
  } finally {
    if (currentSequence === requestSequence) loading.value = false
  }
}

async function loadDependencies(): Promise<void> {
  if (props.kind === 'employees') {
    const options = await fetchWorkshopEmployeeOptions()
    workshops.value = options.workshops
    editableEmployeeWorkshops.value = options.editable_workshops.filter(item => !props.lockWorkshop || item.id === props.initialWorkshop)
    return
  }
  if (props.kind === 'operations') {
    crafts.value = (await fetchAllConfigRows<Craft>('crafts', { craft_type: 'INTERNAL' })).data
    return
  }
  workshops.value = (await fetchWorkshopConfigList<Workshop>('workshops', { page: 1, page_size: 100 })).data
}

async function reloadAll(): Promise<void> {
  if (!canView.value) return
  try {
    if (props.kind === 'operations') {
      loading.value = true
      await loadDependencies()
      await loadList()
      return
    }
    await Promise.all([
      loadList(),
      loadDependencies(),
    ])
  } catch (error) {
    if (props.kind === 'operations') loading.value = false
    loadError.value = apiErrorMessage(error, `${metadata.value.title}加载失败，请稍后重试。`)
  }
}

function search(): void {
  page.value = 1
  void loadList()
}

function resetFilters(): void {
  filters.keyword = ''
  filters.status = props.kind === 'crafts' ? 'ACTIVE' : ''
  filters.workshop = props.lockWorkshop || props.kind === 'operations' ? props.initialWorkshop || '' : ''
  filters.position = ''
  filters.isSupervisor = ''
  filters.craftType = ''
  filters.craft = ''
  search()
}

function resetForm(): void {
  form.name = ''
  form.employee = ''
  editingEmployee.value = null
  form.status = 'ACTIVE'
  form.workshop = ''
  form.position = ''
  form.isSupervisor = false
  form.craftType = 'INTERNAL'
  form.planCategory = null
  form.outsourcingCode = null
  form.craft = ''
  form.productName = ''
  editingId.value = ''
  editingEtag.value = ''
}

function openCreate(): void {
  resetForm()
  editorMode.value = 'create'
  editorVisible.value = true
}

async function openEdit(row: WorkshopConfigRecord): Promise<void> {
  if (!canChangeRow(row)) return
  try {
    const detail = await fetchWorkshopConfigDetail(props.kind, row.id)
    const value = detail.data
    if (!canChangeRow(value)) {
      ElMessage.warning('该员工已不在可修改范围，请刷新列表。')
      return
    }
    resetForm()
    editorMode.value = 'edit'
    editingId.value = value.id
    editingEtag.value = detail.etag
    form.name = value.name
    form.status = value.status
    if (props.kind === 'employees') {
      const employee = value as WorkshopEmployee
      editingEmployee.value = employee
      form.employee = employee.employee || ''
      form.workshop = employee.workshop || employee.role_workshop || ''
      form.position = employee.position
      form.isSupervisor = employee.is_supervisor
    } else if (props.kind === 'crafts') {
      const craft = value as Craft
      form.craftType = craft.craft_type
      form.planCategory = craft.plan_category
      form.outsourcingCode = craft.outsourcing_code
      form.workshop = craft.workshop || ''
    } else if (props.kind === 'operations') {
      const operation = value as Operation
      form.productName = operation.product_name
      form.craft = operation.craft
    }
    editorVisible.value = true
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '配置详情加载失败，请刷新后重试。'))
  }
}

function validateForm(): string {
  if (props.kind === 'employees') {
    if (!form.workshop) return '请选择车间。'
    if (!editableEmployeeWorkshops.value.some(item => item.id === form.workshop && item.status === 'ACTIVE')) return '请选择有修改权限的启用车间。'
    if (!form.position.trim()) return '请输入岗位。'
  }
  if (props.kind === 'crafts') {
    if (!form.name.trim()) return '请输入工艺名称。'
    if (form.craftType === 'INTERNAL' && !form.workshop) return '厂内工艺必须选择车间。'
    if (form.planCategory === 'METAL' && workshops.value.find(item => item.id === form.workshop)?.name !== '金工车间') return '金工计划只能映射金工车间的工艺。'
  }
  if (props.kind === 'operations') {
    if (!form.craft) return '请选择工艺。'
    if (!isMetalCraft(selectedFormCraft.value) && !form.productName.trim()) return '请输入方案名称。'
    if (!form.name.trim()) return '请输入工序名称。'
  }
  return ''
}

function buildPayload(): WorkshopConfigInput {
  if (props.kind === 'employees') {
    return {
      workshop: form.workshop,
      position: form.position.trim(),

      is_supervisor: form.isSupervisor,
      status: form.status as WorkshopEmployeeStatus,
    }
  }
  if (props.kind === 'crafts') {
    return {
      craft_type: form.craftType,
      plan_category: form.craftType === 'INTERNAL' ? form.planCategory : null,
      outsourcing_code: form.craftType === 'EXTERNAL' ? form.outsourcingCode : null,
      workshop: form.craftType === 'INTERNAL' ? form.workshop : null,
      name: form.name.trim(),
      status: form.status as RecordStatus,
    }
  }
  return {
    product_name: isMetalCraft(selectedFormCraft.value) ? '' : form.productName.trim(),
    craft: form.craft,
    name: form.name.trim(),
    status: form.status as RecordStatus,
  }
}

async function save(): Promise<void> {
  if (props.kind === 'employees' && (!editingEmployee.value || !canChangeRow(editingEmployee.value))) return
  const message = validateForm()
  if (message) {
    ElMessage.warning(message)
    return
  }
  saving.value = true
  try {
    const payload = buildPayload()
    if (editorMode.value === 'create') await createWorkshopConfig(props.kind, payload)
    else await updateWorkshopConfig(props.kind, editingId.value, payload, editingEtag.value)
    editorVisible.value = false
    ElMessage.success(editorMode.value === 'create' ? '新增成功。' : '保存成功。')
    emit('saved')
    await reloadAll()
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, '保存失败，请检查填写内容后重试。'))
  } finally {
    saving.value = false
  }
}

async function editSchemeOperations(schemeName: string, action: 'copy' | 'add'): Promise<void> {
  if (!canAdd.value || saving.value) return
  const craft = filters.craft
  const copy = action === 'copy'
  const actionLabel = copy ? '复制方案' : '新增工序'
  const fieldLabel = copy ? '新方案名称' : '工序名称'
  const maxLength = copy ? 200 : 150
  try {
    const { value } = await ElMessageBox.prompt(`当前方案 ${schemeName}`, actionLabel, {
      confirmButtonText: copy ? '复制' : '添加',
      inputPlaceholder: `请输入${fieldLabel}`,
      inputValidator: (input) => {
        const name = input?.trim()
        if (!name) return `请输入${fieldLabel}。`
        if (name.length > maxLength) return `${fieldLabel}不能超过 ${maxLength} 字。`
        if (copy && name === schemeName) return '请输入不同的新方案名称。'
        return true
      },
    })
    saving.value = true
    const name = value.trim()
    if (copy) {
      await copyOperationScheme(craft, schemeName, name)
      filters.keyword = name
    } else {
      await createWorkshopConfig('operations', { craft, product_name: schemeName, name, status: 'ACTIVE' })
      filters.keyword = schemeName
      filters.status = 'ACTIVE'
    }
    ElMessage.success(`${actionLabel}成功。`)
    await reloadAll()
    emit('schemes-changed')
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(apiErrorMessage(error, `${actionLabel}失败，请稍后重试。`))
  } finally {
    saving.value = false
  }
}

async function toggleStatus(row: WorkshopConfigRecord): Promise<void> {
  if (!canChangeRow(row)) return
  const active = row.status === 'ACTIVE'
  const nextStatus = props.kind === 'employees'
    ? (active ? 'LEFT' : 'ACTIVE')
    : (active ? 'INACTIVE' : 'ACTIVE')
  const actionLabel = props.kind === 'employees'
    ? (active ? '结束车间任职' : '恢复车间任职')
    : (active ? '停用' : '启用')
  const name = props.kind === 'employees' ? employeeLabel(row as WorkshopEmployee) : row.name
  let note = `确认${actionLabel}“${name}”吗？`
  if (props.kind === 'employees') note += ' 仅修改车间任职状态，不修改统一员工状态。'
  if (active && props.kind === 'crafts') note += ' 若仍有启用工序，系统会阻止操作。'
  try {
    await ElMessageBox.confirm(note, `${actionLabel}确认`, { type: active ? 'warning' : 'info' })
    const detail = await fetchWorkshopConfigDetail(props.kind, row.id)
    if (!canChangeRow(detail.data)) {
      ElMessage.warning('该员工已不在可修改范围，请刷新列表。')
      return
    }
    await updateWorkshopConfig(props.kind, row.id, { status: nextStatus } as Partial<WorkshopConfigInput>, detail.etag)
    ElMessage.success(`${actionLabel}成功。`)
    await reloadAll()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(apiErrorMessage(error, `${actionLabel}失败，请稍后重试。`))
  }
}

function handleRowAction(command: unknown, row: WorkshopConfigRecord): void {
  if (!canChangeRow(row)) return
  const action = String(command)
  if (action === 'edit') void openEdit(row)
  if (action === 'toggle') void toggleStatus(row)
  if (action === 'delete' && props.kind === 'employees') void removeEmployee(row as WorkshopEmployee)
}

async function removeOperation(row: Operation): Promise<void> {
  if (!canChangeRow(row) || saving.value) return
  saving.value = true
  try {
    const detail = await fetchWorkshopConfigDetail<Operation>('operations', row.id)
    await ElMessageBox.confirm(`永久删除工序“${detail.data.name}”？`, '删除工序', { type: 'warning', confirmButtonText: '确认删除' })
    await deleteWorkshopOperation(row.id, detail.etag)
    ElMessage.success('工序已删除。')
    await reloadAll()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(apiErrorMessage(error, '工序删除失败。'))
  } finally { saving.value = false }
}

async function removeEmployee(row: WorkshopEmployee): Promise<void> {
  if (!canChangeRow(row) || saving.value) return
  try {
    const detail = await fetchWorkshopConfigDetail('employees', row.id)
    if (!canChangeRow(detail.data)) {
      ElMessage.warning('该员工已不在可修改范围，请刷新列表。')
      return
    }
    await ElMessageBox.confirm(`清除“${employeeLabel(row)}”的车间和岗位安排？`, '清除车间安排', { type: 'warning' })
    saving.value = true
    await deleteWorkshopEmployee(row.id, detail.etag)
    ElMessage.success('已清除车间和岗位安排。')
    await reloadAll()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(apiErrorMessage(error, '删除失败，请刷新后重试。'))
  } finally {
    saving.value = false
  }
}

function beforeEditorClose(done: () => void): void {
  if (!saving.value) done()
}

function craftTypeChanged(value: CraftType): void {
  if (value === 'EXTERNAL') {
    form.workshop = ''
    form.planCategory = null
  } else {
    form.outsourcingCode = null
  }
}

onMounted(() => { void reloadAll() })
</script>

<template>
  <section class="manager" :class="{ 'manager--operations': kind === 'operations' }" :data-testid="`workshop-manager-${kind}`">
    <div v-if="!canView" class="manager-state">
      <h2>无权查看{{ metadata.title }}</h2>
      <p>请联系管理员开通对应的模型查看权限。</p>
    </div>

    <template v-else>
      <ElAlert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon class="load-error" />

      <div class="filter-panel">
        <div class="field field--search">
          <ElInput v-model="filters.keyword" clearable :prefix-icon="Search" :placeholder="isTubeOperationView ? '搜索工序' : metadata.search" aria-label="关键词" @keyup.enter="search" />
        </div>
        <div v-if="kind !== 'operations'" class="field">
          <ElSelect v-model="filters.workshop" :disabled="lockWorkshop" clearable placeholder="全部车间" aria-label="车间" @change="search">
            <ElOption v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </div>
        <div v-if="kind === 'employees'" class="field">
          <ElInput v-model="filters.position" clearable placeholder="全部岗位" aria-label="岗位" />
        </div>
        <div v-if="kind === 'employees'" class="field field--small">
          <ElSelect v-model="filters.isSupervisor" clearable placeholder="是否主管" aria-label="是否主管" @change="search">
            <ElOption label="是" :value="true" /><ElOption label="否" :value="false" />
          </ElSelect>
        </div>
        <div v-if="kind === 'crafts'" class="field field--small">
          <ElSelect v-model="filters.craftType" clearable placeholder="全部类型" aria-label="类型" @change="search">
            <ElOption label="厂内" value="INTERNAL" /><ElOption label="厂外" value="EXTERNAL" />
          </ElSelect>
        </div>
        <div class="field field--small">
          <ElSelect v-model="statusFilter" :clearable="!isTagOperationView" placeholder="全部状态" :aria-label="kind === 'employees' ? '车间任职状态' : '状态'" @change="search">
            <ElOption :label="kind === 'employees' ? '任职中' : '启用'" value="ACTIVE" />
            <ElOption :label="kind === 'employees' ? '已离岗' : '停用'" :value="kind === 'employees' ? 'LEFT' : 'INACTIVE'" />
          </ElSelect>
        </div>
        <div class="filter-actions">
          <ElButton type="primary" @click="search">查询</ElButton>
          <ElButton @click="resetFilters">重置</ElButton>
          <ElButton :icon="Refresh" aria-label="刷新" @click="reloadAll">刷新</ElButton>
        </div>
        <ElButton v-if="canAdd" class="filter-create" type="primary" :icon="Plus" @click="openCreate">{{ metadata.createLabel }}</ElButton>
      </div>

      <div class="table-card">
        <ElTabs v-if="kind === 'operations' && operationCrafts.length" v-model="filters.craft"
          class="operation-tabs operation-craft-tabs" aria-label="工艺" @tab-change="search">
          <ElTabPane v-for="item in operationCrafts" :key="item.id" :name="item.id" :label="item.name" />
        </ElTabs>
        <div class="table-region">
        <ElTable v-if="kind === 'employees'" v-loading="loading" :data="employeeRows" row-key="id" height="100%">
          <ElTableColumn prop="workshop_name" label="车间" min-width="180" fixed />
          <ElTableColumn prop="position" label="岗位" min-width="180" />
          <ElTableColumn label="姓名" min-width="160" show-overflow-tooltip><template #default="{ row }">{{ employeeLabel(row) }}</template></ElTableColumn>
          <ElTableColumn prop="department" label="部门" min-width="160" show-overflow-tooltip />
          <ElTableColumn prop="roles" label="角色" min-width="180" show-overflow-tooltip />
          <ElTableColumn label="角色对应车间" min-width="150" show-overflow-tooltip><template #default="{ row }">{{ row.role_workshop_name || '—' }}</template></ElTableColumn>
          <ElTableColumn label="是否为主管" width="130"><template #default="{ row }"><ElTag :type="row.is_supervisor ? 'success' : 'info'" effect="dark">{{ row.is_supervisor ? '是' : '否' }}</ElTag></template></ElTableColumn>
          <ElTableColumn label="车间任职" width="110"><template #default="{ row }"><ElTag :type="!row.workshop ? 'info' : row.status === 'ACTIVE' ? 'success' : 'warning'" effect="dark">{{ !row.workshop ? '未安排' : row.status === 'ACTIVE' ? '任职中' : '已离岗' }}</ElTag></template></ElTableColumn>
          <ElTableColumn label="更新时间" min-width="180"><template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template></ElTableColumn>
          <ElTableColumn v-if="canChange" label="操作" width="80" fixed="right"><template #default="{ row }"><ElDropdown v-if="canChangeRow(row)" trigger="click" @command="handleRowAction($event, row)"><ActionSelectButton aria-label="选择操作" /><template #dropdown><ElDropdownMenu><ElDropdownItem command="edit">编辑</ElDropdownItem><ElDropdownItem command="toggle" :disabled="!row.workshop">{{ row.status === 'ACTIVE' ? '结束车间任职' : '恢复车间任职' }}</ElDropdownItem><ElDropdownItem command="delete" divided :disabled="saving || !row.workshop">清除安排</ElDropdownItem></ElDropdownMenu></template></ElDropdown></template></ElTableColumn>
          <template #empty><ElEmpty description="暂无生产部员工" /></template>
        </ElTable>

        <ElTable v-else-if="kind === 'crafts'" v-loading="loading" :data="craftRows" row-key="id" height="100%">
          <ElTableColumn prop="craft_type_display" label="类型" width="110" fixed />
          <ElTableColumn label="计划分类" width="110"><template #default="{ row }">{{ row.plan_category_display || '—' }}</template></ElTableColumn>
          <ElTableColumn label="委外分类" width="110"><template #default="{ row }">{{ row.outsourcing_code_display || '—' }}</template></ElTableColumn>
          <ElTableColumn label="车间" min-width="180"><template #default="{ row }">{{ row.workshop_name || '—' }}</template></ElTableColumn>
          <ElTableColumn prop="name" label="工艺名称" min-width="240" />
          <ElTableColumn label="状态" width="100"><template #default="{ row }"><ElTag :type="row.status === 'ACTIVE' ? 'success' : 'info'" effect="dark">{{ row.status_display }}</ElTag></template></ElTableColumn>
          <ElTableColumn prop="operation_count" label="工序数" width="110" />
          <ElTableColumn label="更新时间" min-width="180"><template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template></ElTableColumn>
          <ElTableColumn v-if="canChange" label="操作" width="80" fixed="right"><template #default="{ row }"><ElDropdown trigger="click" @command="handleRowAction($event, row)"><ActionSelectButton aria-label="选择操作" /><template #dropdown><ElDropdownMenu><ElDropdownItem command="edit">编辑</ElDropdownItem><ElDropdownItem command="toggle">{{ row.status === 'ACTIVE' ? '停用' : '启用' }}</ElDropdownItem></ElDropdownMenu></template></ElDropdown></template></ElTableColumn>
          <template #empty><ElEmpty description="暂无工艺资料" /></template>
        </ElTable>

        <div v-else-if="isTagOperationView" ref="operationTagRegion" v-loading="loading" class="operation-tag-region">
          <ElEmpty v-if="!loading && !operationRows.length" description="暂无工序资料" />
          <div v-else :class="{
            'operation-scheme-grid': isGroupedOperationView,
            'operation-scheme-grid--picker': selectableSchemeNames !== undefined,
            'operation-scheme-grid--cutting': selectedOperationCraft?.plan_category === 'CUTTING',
          }">
            <div v-for="group in operationTagGroups" :key="group.name" :class="{
              'operation-scheme-card': isGroupedOperationView,
              'operation-scheme-card--selected': selectedSchemeName === group.name,
            }" :aria-current="selectedSchemeName === group.name ? 'true' : undefined">
              <div v-if="isGroupedOperationView" class="operation-scheme-card__title">
                <h3 :title="group.name">{{ group.name || '未填写方案名称' }}</h3>
                <button v-if="group.name && selectableSchemes.has(group.name)" type="button" class="operation-scheme-card__action"
                  :aria-label="`选用工价方案 ${group.name}`" @click="emit('select-scheme', group.name)">选用</button>
                <template v-if="canAdd && group.name">
                  <button type="button" class="operation-scheme-card__action" title="复制方案" :aria-label="`复制方案 ${group.name}`"
                    :disabled="saving" @click="editSchemeOperations(group.name, 'copy')"><ElIcon><CopyDocument /></ElIcon></button>
                  <button type="button" class="operation-scheme-card__action" title="新增工序" :aria-label="`新增工序 ${group.name}`"
                    :disabled="saving" @click="editSchemeOperations(group.name, 'add')"><ElIcon><Plus /></ElIcon></button>
                </template>
              </div>
              <ul class="operation-tags">
                <li v-for="row in group.operations" :key="row.id" class="operation-tag">
                  <button v-if="canChangeRow(row)" type="button" class="operation-tag__name" title="编辑工序" @click="openEdit(row)">{{ row.name }}</button>
                  <span v-else>{{ row.name }}</span>
                  <button v-if="canChangeRow(row) && row.status === 'ACTIVE'" type="button" class="operation-tag__remove"
                    :aria-label="`删除工序 ${row.name}`" title="删除工序" :disabled="saving" @click="removeOperation(row)">
                    <ElIcon><Delete /></ElIcon>
                  </button>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <ElTable v-else v-loading="loading" :data="operationRows" row-key="id" height="100%">
          <ElTableColumn prop="product_name" label="方案名称" min-width="210" show-overflow-tooltip />
          <ElTableColumn prop="name" label="工序名称" min-width="210" show-overflow-tooltip />
          <ElTableColumn label="状态" width="90"><template #default="{ row }"><ElTag :type="row.status === 'ACTIVE' ? 'success' : 'info'" effect="dark">{{ row.status_display }}</ElTag></template></ElTableColumn>
          <ElTableColumn label="更新时间" min-width="180"><template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template></ElTableColumn>
          <ElTableColumn v-if="canChange" label="操作" width="80" fixed="right"><template #default="{ row }"><ElDropdown trigger="click" @command="handleRowAction($event, row)"><ActionSelectButton aria-label="选择操作" /><template #dropdown><ElDropdownMenu><ElDropdownItem command="edit">编辑</ElDropdownItem><ElDropdownItem command="toggle">{{ row.status === 'ACTIVE' ? '停用' : '启用' }}</ElDropdownItem></ElDropdownMenu></template></ElDropdown></template></ElTableColumn>
          <template #empty><ElEmpty :description="operationCrafts.length ? '暂无工序资料' : '暂无厂内工艺'" /></template>
        </ElTable>
        </div>

        <footer v-if="total > 0 && !isTagOperationView" class="pagination-bar"><span>共 {{ total }} 条</span><ElPagination v-model:current-page="page" v-model:page-size="pageSize" :total="total" :page-sizes="[20, 50, 100]" layout="sizes, prev, pager, next" @current-change="loadList" @size-change="page = 1; loadList()" /></footer>
      </div>
    </template>

    <AppWindowDialog v-model="editorVisible" :title="`${editorMode === 'create' ? '新增' : '编辑'}${metadata.title.replace('管理', '')}`" :width="editorWidth" :height="editorHeight" destroy-on-close class="workshop-editor-dialog" :close-on-click-modal="!saving" :close-on-press-escape="!saving" :before-close="beforeEditorClose">
      <ElForm label-position="top" class="editor-form">
        <template v-if="kind === 'employees'">
          <ElFormItem label="车间" required>
            <ElInput v-if="editingEmployee?.role_workshop" :model-value="editingEmployee.role_workshop_name || '按角色对应车间'" disabled />
            <ElSelect v-else v-model="form.workshop" filterable placeholder="请选择车间"><ElOption v-for="item in editableEmployeeWorkshops" :key="item.id" :label="item.name" :value="item.id" :disabled="item.status !== 'ACTIVE'" /></ElSelect>
          </ElFormItem>
          <ElFormItem label="岗位" required><ElInput v-model="form.position" maxlength="100" placeholder="请输入岗位" /></ElFormItem>
          <ElFormItem label="员工"><span>{{ editingEmployee ? employeeLabel(editingEmployee) : '' }}</span></ElFormItem>
          <ElFormItem label="是否为主管" required><ElSelect v-model="form.isSupervisor"><ElOption label="是" :value="true" /><ElOption label="否" :value="false" /></ElSelect></ElFormItem>
          <ElFormItem label="车间任职状态" required><ElSelect v-model="form.status"><ElOption label="任职中" value="ACTIVE"  /><ElOption label="已离岗" value="LEFT" /></ElSelect></ElFormItem>
          <ElAlert title="主管为必选“是/否”，同一车间允许多名主管；状态变化不会覆盖主管值。此处状态仅表示车间任职，不修改统一员工状态。" type="success" :closable="false" />
        </template>
        <template v-else-if="kind === 'crafts'">
          <ElFormItem label="类型" required><ElSelect v-model="form.craftType" @change="craftTypeChanged"><ElOption label="厂内" value="INTERNAL" /><ElOption label="厂外" value="EXTERNAL" /></ElSelect></ElFormItem>
          <ElFormItem label="车间" :required="form.craftType === 'INTERNAL'"><ElSelect v-model="form.workshop" :disabled="form.craftType === 'EXTERNAL'" clearable filterable :placeholder="form.craftType === 'EXTERNAL' ? '厂外工艺无需填写' : '请选择车间'"><ElOption v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" :disabled="item.status !== 'ACTIVE'" /></ElSelect></ElFormItem>
          <ElFormItem label="计划分类"><ElSelect v-model="form.planCategory" :disabled="form.craftType === 'EXTERNAL'" clearable placeholder="可选，用于归入四类计划"><ElOption label="金工计划" value="METAL" /><ElOption label="裁剪计划" value="CUTTING" /><ElOption label="车缝计划" value="SEWING" /><ElOption label="装配计划" value="ASSEMBLY" /></ElSelect></ElFormItem>
          <ElFormItem label="委外分类"><ElSelect v-model="form.outsourcingCode" :disabled="form.craftType === 'INTERNAL'" clearable placeholder="核对真实工艺后选择"><ElOption label="喷塑" value="POWDER_COATING" /><ElOption label="丝印" value="SCREEN_PRINTING" /><ElOption label="刺绣" value="EMBROIDERY" /><ElOption label="裁剪" value="CUTTING" /><ElOption label="车缝" value="SEWING" /></ElSelect></ElFormItem>
          <ElFormItem label="工艺名称" required><ElInput v-model="form.name" maxlength="100" placeholder="请输入工艺名称" /></ElFormItem>
          <ElFormItem label="状态" required><ElSelect v-model="form.status"><ElOption label="启用" value="ACTIVE" /><ElOption label="停用" value="INACTIVE" /></ElSelect></ElFormItem>
          <ElAlert title="厂内必须选择车间，计划分类用于归入金工、裁剪、车缝或装配计划；厂外工艺不参与四类计划。" type="warning" :closable="false" />
        </template>
        <template v-else>
          <ElFormItem label="工艺" required><ElSelect v-model="form.craft" filterable placeholder="请选择工艺"><ElOption v-for="item in crafts" :key="item.id" :label="item.name" :value="item.id" :disabled="item.status !== 'ACTIVE'" /></ElSelect></ElFormItem>
          <ElFormItem v-if="!isMetalCraft(selectedFormCraft)" label="方案名称" required><ElInput v-model="form.productName" maxlength="200" placeholder="请输入方案名称" /></ElFormItem>
          <ElFormItem label="工序名称" required><ElInput v-model="form.name" maxlength="150" placeholder="请输入工序名称" /></ElFormItem>
          <ElFormItem label="状态" required><ElSelect v-model="form.status"><ElOption label="启用" value="ACTIVE" /><ElOption label="停用" value="INACTIVE" /></ElSelect></ElFormItem>
        </template>
      </ElForm>
      <template #footer><ElButton :disabled="saving" @click="editorVisible = false">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">保存</ElButton></template>
    </AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/crm/tokens' as token;

.manager {
  box-sizing: border-box;
  display: flex;
  min-width: 0;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  padding: 14px;
  overflow: hidden;
  color: token.$crm-text-primary;
  background: token.$crm-color-page;
  font-family: token.$crm-font-body;
  --el-color-primary: #{token.$crm-primary};
  --el-border-color: #{token.$crm-border-default};
  --el-fill-color-blank: #{token.$crm-color-surface};
  --el-text-color-primary: #{token.$crm-text-primary};
  --el-text-color-regular: #{token.$crm-text-regular};
}

.filter-panel {
  display: flex;
  min-height: 0;
  flex: none;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  overflow-x: auto;
  border: 1px solid token.$crm-border-default;
  border-radius: token.$crm-radius-2;
  background: token.$crm-color-surface;
}
.field { width: 142px; min-width: 100px; }
.field--search { width: 300px; min-width: 200px; }
.field--small { width: 130px; min-width: 96px; }
.field :deep(.el-select), .field :deep(.el-input) { width: 100%; }
.filter-actions { display: flex; flex: none; gap: 8px; }
.filter-actions :deep(.el-button + .el-button) { margin-left: 0; }
.filter-create { min-width: 140px; flex: none; margin-left: auto; }

.manager :deep(.el-button),
.manager :deep(.el-input:not(.el-textarea) .el-input__wrapper),
.manager :deep(.el-select__wrapper),
.manager :deep(.el-input-number),
.manager :deep(.el-input-number .el-input__wrapper) {
  box-sizing: border-box;
  height: 32px !important;
  min-height: 32px !important;
  border-radius: token.$crm-radius-2;
}
.manager :deep(.el-button--primary) { border-color: var(--erp-button-primary-border); color: var(--erp-color-text-inverse); background: var(--erp-button-primary-surface); }
.manager :deep(.el-button--primary:hover) { border-color: var(--erp-button-primary-border); background: var(--erp-button-primary-hover-surface); }
.manager :deep(.el-input:not(.el-textarea) .el-input__wrapper),
.manager :deep(.el-select__wrapper),
.manager :deep(.el-input-number),
.manager :deep(.el-input-number .el-input__wrapper) {
  border-radius: var(--erp-radius-control);
  background: var(--erp-input-surface);
  box-shadow: var(--erp-input-shadow), 0 0 0 1px var(--erp-input-border) inset;
}
.manager :deep(.el-input:not(.el-textarea) .el-input__wrapper.is-focus),
.manager :deep(.el-select__wrapper.is-focused),
.manager :deep(.el-input-number .el-input__wrapper.is-focus) { box-shadow: var(--erp-input-shadow), 0 0 0 1px var(--erp-input-focus-border) inset; }
.manager :deep(.el-input.is-disabled .el-input__wrapper),
.manager :deep(.el-select__wrapper.is-disabled) { background: var(--erp-input-disabled-background); }

.load-error { flex: none; margin: 0 0 10px; }
.table-card { display: flex; min-height: 0; flex: 1; flex-direction: column; margin-top: 14px; overflow: hidden; border: 1px solid token.$crm-border-default; border-radius: token.$crm-radius-2; background: token.$crm-color-surface; }
.manager--operations {
  .filter-panel, .table-card {
    border-color: var(--erp-glass-border);
    border-radius: var(--erp-glass-radius);
    background: var(--erp-glass-background);
  }
  .filter-panel { flex-wrap: wrap; padding: 8px 12px; overflow: visible; }
  .table-card { margin-top: var(--erp-toolbar-table-gap); }
}
.operation-tabs {
  min-width: 0;
  flex: none;
  padding: 0 12px;
  border-bottom: 1px solid var(--erp-color-border-subtle);

  :deep(.el-tabs__header), :deep(.el-tabs__nav-wrap) { margin: 0; }
  :deep(.el-tabs__content), :deep(.el-tabs__nav-wrap::after) { display: none; }
  :deep(.el-tabs__nav-next), :deep(.el-tabs__nav-prev) { line-height: 32px; }
  :deep(.el-tabs__item) { height: 32px; padding: 0 12px; color: var(--erp-color-text-regular); font-size: 13px; }
  :deep(.el-tabs__item:hover), :deep(.el-tabs__item.is-active) { color: var(--erp-color-brand); }
  :deep(.el-tabs__item.is-active) { font-weight: 600; }
  :deep(.el-tabs__active-bar) { height: 3px; border-radius: 4px 4px 1px 1px; background: var(--erp-tab-active-indicator); }
}
.table-region { min-height: 0; flex: 1; }
.table-region > :deep(.el-table) { height: 100%; }
.operation-tag-region {
  box-sizing: border-box;
  height: 100%;
  padding: 14px 16px;
  overflow: auto;
}
.operation-scheme-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 400px), 1fr));
  grid-auto-rows: 384px;
  gap: 14px;
}
.operation-scheme-grid--picker {
  /* 外层负责滚动，内层按最高卡片统一行高，少量搜索结果也不拉满整屏。 */
  grid-template-columns: repeat(auto-fill, minmax(min(100%, var(--scheme-card-width, 400px)), 1fr));
  grid-auto-rows: 1fr;

  &.operation-scheme-grid--cutting { --scheme-card-width: 320px; }
}
.operation-scheme-card {
  box-sizing: border-box;
  display: flex;
  min-width: 0;
  max-height: 384px;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-glass-radius);
  background: var(--erp-color-surface);
}
.operation-scheme-card--selected { border: 2px solid var(--erp-color-brand); }
.operation-scheme-card__title {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--erp-table-grid);
  background: var(--erp-table-header-fill);
  color: var(--erp-table-header-text);
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
}
.operation-scheme-card__title h3 {
  min-width: 0;
  flex: 1;
  margin: 0;
  overflow: hidden;
  font: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.operation-scheme-card__action {
  display: inline-flex;
  min-width: 22px;
  height: 22px;
  flex: none;
  align-items: center;
  justify-content: center;
  padding: 0 3px;
  border: 0;
  border-radius: var(--erp-radius-control);
  background: transparent;
  color: var(--erp-color-brand);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.operation-scheme-card__action:hover:not(:disabled) { background: var(--erp-color-hover); }
.operation-scheme-card__action:disabled { opacity: .5; cursor: not-allowed; }
.operation-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.operation-scheme-card .operation-tags {
  min-height: 0;
  flex: 1;
  align-content: start;
  padding: 12px;
  overflow: auto;
}
.operation-tag {
  position: relative;
  box-sizing: border-box;
  display: flex;
  min-height: 34px;
  max-width: 100%;
  align-items: center;
  padding: 6px 29px 6px 12px;
  border: 1px solid var(--erp-table-grid);
  border-radius: token.$crm-radius-2;
  background: var(--erp-color-hover);
  color: var(--erp-table-text);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.operation-tag__name, .operation-tag__remove {
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
}
.operation-tag__name { min-width: 0; text-align: left; overflow-wrap: anywhere; }
.operation-tag__remove {
  position: absolute;
  top: 1px;
  right: 2px;
  display: grid;
  width: 24px;
  height: 24px;
  place-items: center;
  border-radius: token.$crm-radius-2;
  color: var(--el-color-danger);
  opacity: 0;
  pointer-events: none;
}
.operation-tag:hover .operation-tag__remove, .operation-tag:focus-within .operation-tag__remove { opacity: 1; pointer-events: auto; }
.operation-tag__remove:hover { background: var(--el-color-danger-light-9); }
@media (hover: none) {
  .operation-tag__remove { opacity: 1; pointer-events: auto; }
}
.table-card :deep(.el-table) { --el-table-border-color: var(--erp-table-grid); --el-table-header-bg-color: var(--erp-table-header-fill); --el-table-tr-bg-color: var(--erp-table-body-fill); --el-table-row-hover-bg-color: var(--erp-color-hover); color: var(--erp-table-text); font-size: 12px; }
.table-card :deep(.el-table__header-wrapper th.el-table__cell) { height: 44px; padding: 0; color: var(--erp-table-header-text); background: var(--erp-table-header-fill); font-size: 11px; line-height: 16px; }
.table-card :deep(.el-table__body-wrapper td.el-table__cell) { height: 40px; padding: 0; }
.table-card :deep(.cell) { padding-right: 16px; padding-left: 16px; line-height: 18px; }
.table-card :deep(.el-tag) { min-width: 56px; height: 24px; padding: 0 8px; border: 0; border-radius: token.$crm-radius-pill; color: var(--erp-color-text-inverse); font-size: 12px; font-weight: 500; line-height: 24px; }
.table-card :deep(.el-tag--success) { background: var(--erp-tag-success-background); }
.table-card :deep(.el-tag--warning) { background: var(--erp-tag-warning-background); }
.table-card :deep(.el-tag--info) { background: var(--erp-tag-neutral-background); }
.pagination-bar { box-sizing: border-box; display: flex; height: 48px; flex: none; align-items: center; justify-content: space-between; padding: 8px 12px 8px 16px; border-top: 1px solid token.$crm-border-default; color: token.$crm-text-secondary; font-size: 12px; }
.pagination-bar :deep(.el-pagination) { height: 32px; margin: 0; }
.pagination-bar :deep(.el-pagination button), .pagination-bar :deep(.el-pager li), .pagination-bar :deep(.el-select__wrapper) { min-height: 32px; }

.manager-state { display: grid; height: 100%; place-content: center; text-align: center; }
.manager-state h2 { margin: 0 0 8px; font-family: token.$crm-font-display; }
.manager-state p { margin: 0; color: token.$crm-text-muted; }
.editor-form { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 16px; }
.employee-identity-note, .employee-identity-error { display: block; width: 100%; margin-top: 6px; line-height: 1.5; overflow-wrap: anywhere; }
.employee-identity-note { color: var(--el-text-color-secondary); }
.employee-identity-error { color: var(--el-color-danger); }
.editor-form :deep(.el-select), .editor-form :deep(.el-input-number) { width: 100%; }
.editor-form :deep(.el-alert) { grid-column: 1 / -1; border-radius: token.$crm-radius-2; }
.editor-form :deep(.el-textarea__inner) { border-radius: var(--erp-radius-control); background: var(--erp-input-surface); box-shadow: var(--erp-input-shadow), 0 0 0 1px var(--erp-input-border) inset; }
.editor-form :deep(.el-textarea__inner:focus) { box-shadow: var(--erp-input-shadow), 0 0 0 1px var(--erp-input-focus-border) inset; }

:global(.workshop-editor-dialog .editor-form .el-input:not(.el-textarea) .el-input__wrapper),
:global(.workshop-editor-dialog .editor-form .el-select__wrapper),
:global(.workshop-editor-dialog .editor-form .el-input-number),
:global(.workshop-editor-dialog .editor-form .el-input-number .el-input__wrapper) {
  box-sizing: border-box;
  height: 32px !important;
  min-height: 32px !important;
}

@media (max-width: 900px) {
  .editor-form { grid-template-columns: 1fr; }
}
</style>
