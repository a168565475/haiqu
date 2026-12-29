<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { isAxiosError } from 'axios'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchEmployeeAssignments, saveEmployeeAssignments } from '@/api/employeeAssignments'
import type { AssignmentEmployee, AssignmentOperation, AssignmentProduct, EmployeeAssignment, EmployeeAssignmentBoard, EmployeeAssignmentChange } from '@/types/employeeAssignments'
import type { PlanCategory } from '@/types/productionScheduling'
import { compactDecimal } from '@/utils/compactDecimal'
import { taskRequestMessage } from '@/utils/taskFeedback'

const props = defineProps<{ category: PlanCategory; planCategories?: PlanCategory[] }>()
const open = defineModel<boolean>({ required: true })
const categoryNames = { METAL: '金工', CUTTING: '裁剪', SEWING: '车缝', ASSEMBLY: '装配' }
const categories = computed<PlanCategory[]>(() => {
  const sibling = props.category === 'CUTTING' ? 'SEWING' : props.category === 'SEWING' ? 'CUTTING' : null
  return sibling && props.planCategories?.includes(props.category) && props.planCategories.includes(sibling)
    ? [props.category, sibling] : [props.category]
})
const boards = ref<Partial<Record<PlanCategory, EmployeeAssignmentBoard>>>({})
const employees = computed(() => {
  type OverviewEmployee = Omit<AssignmentEmployee, 'assignments'> & { assignments: (EmployeeAssignment & { category: PlanCategory })[] }
  const merged = new Map<string, OverviewEmployee>()
  for (const category of categories.value) {
    for (const person of boards.value[category]?.employees ?? []) {
      const row: OverviewEmployee = merged.get(person.id) ?? { ...person, assignments: [] }
      row.can_manage ||= person.can_manage
      row.assignments.push(...person.assignments.map(operation => ({ ...operation, category })))
      merged.set(person.id, row)
    }
  }
  for (const person of merged.values()) {
    person.assignments.sort((a, b) => Number(b.status === 'IN_PROGRESS') - Number(a.status === 'IN_PROGRESS'))
  }
  return [...merged.values()]
})
const products = ref<AssignmentProduct[]>([])
const moreProducts = ref(false)
const operations = ref<AssignmentOperation[]>([])
const checked = ref<string[]>([])
const editing = ref<AssignmentEmployee[]>([])
type DraftRow = { employeeId: string; operation: AssignmentOperation; line: number | null }
type TabDraft = { category: PlanCategory; employees: AssignmentEmployee[]; rows: DraftRow[]; error: string; conflict: boolean }
const editCategory = ref<PlanCategory>(props.category)
const tabs = ref<Partial<Record<PlanCategory, TabDraft>>>({})
let resume: TabDraft | undefined
const draft = ref<DraftRow[]>([])
const product = ref('')
const loading = ref(false)
const searching = ref(false)
const loadingOperations = ref(false)
const saving = ref(false)
const loadError = ref('')
const selectionError = ref('')
const failedLookup = ref<{ search: string } | { schedule_product_id: string }>()
const saveError = ref('')
const conflict = ref(false)
const savedCount = ref(0)
let boardRequest = 0
let productRequest = 0
let operationRequest = 0

function sameOperation(a: AssignmentOperation, b: AssignmentOperation) {
  return a.schedule_product_id === b.schedule_product_id && a.work_item_id === b.work_item_id
}
function operationLabel(operation: AssignmentOperation) {
  return [operation.operation_name, operation.display_name].filter((value, i, all) => value && all.indexOf(value) === i).join(' · ')
}
function quantity(value: string | null, unit: string) {
  return value === null ? '—' : [compactDecimal(value), unit].filter(Boolean).join(' ')
}
const selectedEmployees = computed(() => employees.value.filter(employee => checked.value.includes(employee.id)))
const workshopNames = computed(() => Array.from(new Set(employees.value.map(person => person.workshop_name))).join('、'))
const editCategories = computed(() => categories.value.filter(category =>
  editing.value.every(person => boards.value[category]?.employees.some(row => row.id === person.id && row.can_manage))))
const pickable = computed(() => operations.value.filter(operation => operation.status === 'IN_PROGRESS'
  && operation.workshop_id === editing.value[0]?.workshop_id))
const changes = computed(() => {
  const result: EmployeeAssignmentChange[] = []
  for (const employee of editing.value) {
    const rows = draft.value.filter(row => row.employeeId === employee.id)
    const change: EmployeeAssignmentChange = { employee_id: employee.id, etag: employee.etag, add: [], remove: [] }
    for (const { operation, line } of rows) {
      const original = employee.assignments.find(item => sameOperation(item, operation))
      if (original && original.production_line === line) continue
      change.add.push({ schedule_product_id: operation.schedule_product_id, work_item_id: operation.work_item_id,
        ...(line === null ? {} : { production_line: line }) })
    }
    for (const item of employee.assignments) {
      if (!rows.some(row => sameOperation(row.operation, item))) {
        change.remove.push({ schedule_product_id: item.schedule_product_id, work_item_id: item.work_item_id })
      }
    }
    if (change.add.length || change.remove.length) result.push(change)
  }
  return result
})
const needsLine = computed(() => props.category === 'ASSEMBLY' && changes.value.some(change => change.add.some(item => !item.production_line)))
const savedAssignmentTask = computed(() => {
  const options = pickable.value
  if (!options.length || loadingOperations.value || changes.value.length || selectionError.value || saveError.value ||
      Object.keys(tabs.value).some(key => key !== editCategory.value)) return undefined
  const allSaved = options.every(op => editing.value.every(person =>
    person.assignments.some(item => sameOperation(item, op) && (editCategory.value !== 'ASSEMBLY' || item.production_line !== null))))
  return allSaved ? options[0]!.task_number : undefined
})

function clearSelectors() {
  product.value = ''
  operations.value = []
  selectionError.value = ''
  failedLookup.value = undefined
  saveError.value = ''
  conflict.value = false
  searching.value = loadingOperations.value = false
  productRequest++
  operationRequest++
}
function cancelEdit() {
  editing.value = []
  draft.value = []
  tabs.value = {}
  clearSelectors()
}
function errorMessage(error: unknown) {
  return isAxiosError(error) && error.response?.data?.error?.code === 'DATABASE_MIGRATION_REQUIRED'
    ? String(error.response.data.error.message) : taskRequestMessage(error)
}
async function load() {
  const request = ++boardRequest
  cancelEdit()
  checked.value = []
  boards.value = {}
  products.value = []
  loadError.value = ''
  saving.value = false
  if (!open.value) return
  loading.value = true
  try {
    const data = await Promise.all(categories.value.map(async category => [category, await fetchEmployeeAssignments(category)] as const))
    if (request !== boardRequest) return
    boards.value = Object.fromEntries(data)
    if (resume) {
      const pending = resume
      resume = undefined
      if (pending.employees.every(person => boards.value[pending.category]?.employees.some(row => row.id === person.id && row.can_manage))) {
        tabs.value[pending.category] = pending
        activate(pending.category, pending.employees)
      }
    }
  } catch (error) {
    if (request === boardRequest) loadError.value = errorMessage(error)
  } finally {
    if (request === boardRequest) loading.value = false
  }
}
watch([open, () => categories.value.join(',')], () => { resume = undefined; void load() }, { immediate: true })
onBeforeUnmount(() => { boardRequest++; productRequest++; operationRequest++ })

function edit(people: AssignmentEmployee[]) {
  if (!people.length || people.some(person => !person.can_manage || person.workshop_id !== people[0]!.workshop_id)) return
  cancelEdit()
  editing.value = people
  const working = editCategories.value.filter(category => boards.value[category]?.employees.some(
    person => people.some(row => row.id === person.id) && person.assignments.some(item => item.status === 'IN_PROGRESS')))
  const first = working.length === 1 ? working[0] : editCategories.value[0]
  if (first) activate(first, people)
  else cancelEdit()
}
function activate(category: PlanCategory, people: AssignmentEmployee[]) {
  const board = boards.value[category]!
  const existing = tabs.value[category]
  clearSelectors()
  editCategory.value = category
  products.value = board.products
  moreProducts.value = board.has_more_products
  editing.value = existing?.employees ?? board.employees.filter(person => people.some(selected => selected.id === person.id))
  draft.value = existing?.rows ?? editing.value.flatMap(person => person.assignments.map(operation => ({
    employeeId: person.id, operation, line: operation.production_line,
  })))
  saveError.value = existing?.error ?? ''
  conflict.value = existing?.conflict ?? false
}
function changeCategory(category: PlanCategory) {
  if (category === editCategory.value || saving.value || !editCategories.value.includes(category)) return
  const current = editCategory.value
  if (changes.value.length) {
    tabs.value[current] = { category: current, employees: editing.value, rows: draft.value, error: saveError.value, conflict: conflict.value }
  } else delete tabs.value[current]
  activate(category, editing.value)
}
async function searchProducts(search: string) {
  const request = ++productRequest
  searching.value = true
  selectionError.value = ''
  try {
    const data = await fetchEmployeeAssignments(editCategory.value, { search })
    if (request === productRequest) {
      products.value = data.products
      moreProducts.value = data.has_more_products
    }
  } catch (error) {
    if (request === productRequest) {
      failedLookup.value = { search }
      selectionError.value = errorMessage(error)
    }
  } finally {
    if (request === productRequest) searching.value = false
  }
}
async function selectProduct(id: string) {
  const request = ++operationRequest
  operations.value = []
  selectionError.value = ''
  loadingOperations.value = true
  try {
    const data = await fetchEmployeeAssignments(editCategory.value, { schedule_product_id: id })
    if (request === operationRequest) operations.value = data.operations
  } catch (error) {
    if (request === operationRequest) {
      failedLookup.value = { schedule_product_id: id }
      selectionError.value = errorMessage(error)
    }
  } finally {
    if (request === operationRequest) loadingOperations.value = false
  }
}
function retryLookup() {
  const lookup = failedLookup.value
  if (lookup && 'search' in lookup) void searchProducts(lookup.search)
  else if (lookup) void selectProduct(lookup.schedule_product_id)
}
function includesOperation(person: AssignmentEmployee, operation: AssignmentOperation) {
  return draft.value.some(row => row.employeeId === person.id && sameOperation(row.operation, operation))
}
function addOperation(id: string) {
  const operation = pickable.value.find(item => item.work_item_id === id)
  if (!operation) return
  for (const person of editing.value) {
    if (!includesOperation(person, operation)) {
      const original = person.assignments.find(item => sameOperation(item, operation))
      draft.value.push({ employeeId: person.id, operation, line: original?.production_line ?? null })
    }
  }
}
function reloadAfterEdit() {
  resume = categories.value.map(category => tabs.value[category]).find(tab => tab && tab.category !== editCategory.value)
  return load()
}
async function save() {
  if (saving.value || !changes.value.length || needsLine.value || conflict.value) return
  const request = boardRequest
  saving.value = true
  saveError.value = ''
  try {
    await saveEmployeeAssignments({ category: editCategory.value, changes: changes.value })
    if (request !== boardRequest) return
    ElMessage.success('已保存员工派工。')
    savedCount.value += 1
    await reloadAfterEdit()
  } catch (error) {
    if (request !== boardRequest) return
    conflict.value = isAxiosError(error) && [409, 412, 428].includes(error.response?.status ?? 0)
    saveError.value = errorMessage(error)
  } finally {
    if (request === boardRequest) saving.value = false
  }
}
// 只给新界面的操作引导看进行到哪一步，不能从外面改。
defineExpose({ loading, loadingOperations, saving, employees, editing, product, pickable, draft, changes, needsLine, savedCount })
</script>

<template>
  <AppWindowDialog v-model="open" title="员工派工" :width="1160" :height="710" destroy-on-close
    :close-on-click-modal="false" :before-close="done => { if (!saving) done() }">
    <div v-if="!editing.length" class="assignment-board" v-loading="loading">
      <div v-if="loadError" class="assignment-alert" role="alert">
        <span>{{ loadError }}</span><ElButton size="small" @click="load">重新加载</ElButton>
      </div>
      <template v-else-if="!loading">
        <div v-if="employees.length" class="assignment-toolbar">
          <strong>{{ workshopNames }} · {{ employees.length }} 人</strong>
          <ElButton v-if="employees.some(person => person.can_manage)" :disabled="!checked.length"
            @click="edit(selectedEmployees)">给所选员工派工<span v-if="checked.length">（{{ checked.length }}）</span></ElButton>
        </div>
        <div v-if="employees.length" class="assignment-table-wrap">
          <table aria-label="员工派工明细"><thead><tr>
            <th>员工</th><th>生产任务单号 / 产品</th><th>工序 / 部位</th><th>订单要求</th><th>工序总需</th>
            <th>本人已完成</th><th>状态</th><th>操作</th>
          </tr></thead><tbody v-for="person in employees" :key="person.id">
            <tr v-for="(operation, index) in person.assignments.length ? person.assignments : [null]" :key="index">
              <th v-if="index === 0" scope="rowgroup" :rowspan="person.assignments.length || 1">
                <label class="person"><input v-if="person.can_manage" v-model="checked" type="checkbox" :value="person.id"
                  :aria-label="`选择${person.name}`" :disabled="Boolean(selectedEmployees.length && selectedEmployees[0]?.workshop_id !== person.workshop_id)" />
                  {{ person.name }}</label>
              </th>
              <template v-if="operation">
                <td><strong>{{ operation.task_number }}</strong><small>{{ operation.product_name }}</small></td>
                <td>{{ operationLabel(operation) }}<small v-if="categories.length > 1">{{ categoryNames[operation.category] }}</small>
                  <small v-if="operation.production_line">装配 {{ operation.production_line }} 线</small></td>
                <td>{{ quantity(operation.order_quantity, operation.order_unit) }}</td>
                <td>{{ quantity(operation.required_quantity, operation.unit) }}</td>
                <td>{{ quantity(operation.employee_quantity, operation.unit) }}</td>
              </template><td v-else colspan="5" class="empty-cell">—</td>
              <td><span :class="{'completed': operation?.status === 'COMPLETED'}">{{ operation?.status_display ??
                (categories.length === 1 && ['CUTTING', 'SEWING'].includes(category) ? categoryNames[category] + '未派工' : '未派工') }}</span></td>
              <td v-if="index === 0" :rowspan="person.assignments.length || 1">
                <ElButton v-if="person.can_manage" link type="primary" :aria-label="`调整${person.name}的派工`"
                  @click="edit([person])">{{ person.assignments.length ? '调整' : '派工' }}</ElButton>
              </td>
            </tr>
          </tbody></table>
        </div>
        <ElEmpty v-else description="暂无可查看的车间员工" />
      </template>
    </div>
    <div v-else class="assignment-editor">
      <div class="assignment-toolbar">
        <strong>{{ editing.map(person => person.name).join('、') }}</strong>
        <ElButtonGroup v-if="editCategories.length > 1" aria-label="派工类别">
          <ElButton v-for="tab in editCategories" :key="tab" :type="tab === editCategory ? 'primary' : 'default'"
            :aria-pressed="tab === editCategory" :disabled="saving" @click="changeCategory(tab)">
            {{ categoryNames[tab] }}<template v-if="tab !== editCategory && tabs[tab]"> · 未保存</template>
          </ElButton>
        </ElButtonGroup>
      </div>
      <div class="operation-picker">
        <ElSelect v-model="product" filterable remote :remote-method="searchProducts" :loading="searching"
          aria-label="选择生产任务单或产品" placeholder="搜索生产任务单号或产品" :disabled="saving" @change="selectProduct">
          <ElOption v-for="item in products" :key="item.schedule_product_id" :value="item.schedule_product_id"
            :label="`${item.task_number} · ${item.product_name}`" />
          <template v-if="moreProducts" #footer>已显示前 {{ products.length }} 项，输入单号或产品名可缩小范围。</template>
        </ElSelect>
        <ElSelect model-value="" filterable :loading="loadingOperations" aria-label="选择工序"
          popper-class="assignment-operation-options" :data-saved-assignment-task="savedAssignmentTask"
          placeholder="选择要加入的工序" :disabled="!product || saving" no-data-text="没有可分配工序" @update:model-value="addOperation">
          <ElOption v-for="item in pickable" :key="item.work_item_id" :label="operationLabel(item)" :value="item.work_item_id"
            :disabled="editing.every(person => includesOperation(person, item))" />
        </ElSelect>
      </div>
      <div v-if="selectionError" class="assignment-alert" role="alert">{{ selectionError }}
        <ElButton size="small" @click="retryLookup">重试</ElButton>
      </div>
      <div v-if="draft.length" class="assignment-table-wrap">
        <table aria-label="调整派工明细"><thead><tr><th>员工</th><th>生产任务单号 / 产品</th><th>工序 / 部位</th>
          <th>工序总需</th><th v-if="props.category === 'ASSEMBLY'">装配线</th><th>操作</th></tr></thead>
          <tbody><tr v-for="(row, index) in draft" :key="`${row.employeeId}:${row.operation.schedule_product_id}:${row.operation.work_item_id}`">
            <td>{{ editing.find(person => person.id === row.employeeId)?.name }}</td>
            <td><strong>{{ row.operation.task_number }}</strong><small>{{ row.operation.product_name }}</small></td>
            <td>{{ operationLabel(row.operation) }}</td><td>{{ quantity(row.operation.required_quantity, row.operation.unit) }}</td>
            <td v-if="props.category === 'ASSEMBLY'">
              <ElSelect v-model="row.line" class="assembly-line-select" aria-label="装配线" placeholder="选择装配线"
                :disabled="saving || row.operation.status !== 'IN_PROGRESS'">
                <ElOption v-for="line in [1, 2, 3]" :key="line" :value="line" :label="`${line} 线`" />
              </ElSelect>
            </td>
            <td><ElButton v-if="row.operation.status === 'IN_PROGRESS'" link type="danger" :disabled="saving"
              @click="draft.splice(index, 1)">移除</ElButton><span v-else>{{ row.operation.status_display }}</span></td>
          </tr></tbody>
        </table>
      </div>
      <ElEmpty v-else description="尚未选择工序" :image-size="60" />
      <div v-if="saveError" class="assignment-alert" role="alert">{{ saveError }}
        <ElButton v-if="conflict" size="small" @click="reloadAfterEdit">重新读取派工</ElButton>
      </div>
    </div>
    <template v-if="editing.length" #footer>
      <span v-if="needsLine" class="line-note">请为新增装配工序选择装配线。</span>
      <ElButton :disabled="saving" @click="cancelEdit">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!changes.length || needsLine || conflict" @click="save">保存派工</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.assignment-board { min-height: 160px; }
.assignment-toolbar, .operation-picker, .assignment-alert, .person { display: flex; align-items: center; gap: 10px; }
.assignment-toolbar { justify-content: space-between; margin-bottom: 16px; }
.assignment-toolbar strong { font-size: 15px; }
.operation-picker { margin-bottom: 16px; flex-wrap: wrap; }
.operation-picker .el-select { flex: 1 1 220px; }
.assignment-table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; color: var(--el-text-color-regular); }
th, td { padding: 9px 12px; border: 1px solid var(--el-border-color-lighter); text-align: left; }
th { font-weight: 600; }
thead th { white-space: nowrap; background: var(--el-fill-color-light); }
td strong { font-weight: 500; }
td small { display: block; color: var(--el-text-color-secondary); font-size: 12px; margin-top: 3px; }
.person { white-space: nowrap; gap: 7px; }
.person input { margin: 0; accent-color: var(--el-color-primary); }
.completed { color: var(--el-color-success-dark-2); }
.empty-cell, .line-note { color: var(--el-text-color-secondary); }
.line-note { margin-right: 10px; font-size: 13px; }
.assembly-line-select { width: 120px; }
.assignment-alert { padding: 10px 0; color: var(--el-color-danger); }
</style>
