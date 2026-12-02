<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ActionSheet as VanActionSheet, Button as VanButton, Popup as VanPopup } from 'vant'
import 'vant/es/action-sheet/style'
import 'vant/es/button/style'
import 'vant/es/popup/style'
import { isAxiosError } from 'axios'
import { fetchEmployeeAssignments, saveEmployeeAssignments } from '@/api/employeeAssignments'
import type { AssignmentEmployee, AssignmentOperation, AssignmentProduct, EmployeeAssignmentBoard,
  EmployeeAssignmentChange, PlanCategory } from '@/types/employeeAssignments'
import { errorMessage } from '@/utils/errors'
import { quantityText } from '@/utils/reporting'

const props = defineProps<{ categories: PlanCategory[]; people: AssignmentEmployee[]; boards: Partial<Record<PlanCategory, EmployeeAssignmentBoard>> }>()
const emit = defineEmits<{ saved: []; close: [refresh: boolean] }>()
const names = { METAL: '金工', CUTTING: '裁剪', SEWING: '车缝', ASSEMBLY: '装配' }
const ids = new Set(props.people.map(person => person.id))
const groups = props.categories.flatMap(category => {
  const employees = props.boards[category]?.employees.filter(person => ids.has(person.id) && person.can_manage) ?? []
  return employees.length && employees.length === ids.size ? [{ category, employees }] : []
})
type Row = { category: PlanCategory; person: AssignmentEmployee; operation: AssignmentOperation; line: number | null }
const rows = ref<Row[]>(groups.flatMap(({ category, employees }) => employees.flatMap(person =>
  person.assignments.map(operation => ({ category, person, operation, line: operation.production_line })))))
const working = groups.filter(group => rows.value.some(row => row.category === group.category && row.operation.status === 'IN_PROGRESS'))
const category = ref<PlanCategory>((working.length === 1 ? working[0] : groups[0])?.category ?? props.categories[0])
const step = ref<'edit' | 'products' | 'operations'>(rows.value.length || !groups.length ? 'edit' : 'products')
const keyword = ref('')
const products = ref<AssignmentProduct[]>(props.boards[category.value]?.products ?? [])
const hasMore = ref(props.boards[category.value]?.has_more_products ?? false)
const product = ref<AssignmentProduct>()
const operations = ref<AssignmentOperation[]>([])
const picked = ref<string[]>([])
const lookupError = ref('')
const loadState = ref(false)
const lineRow = ref<Row | null>(null)
const saving = ref(false)
const saveError = ref('')
const committed = ref<PlanCategory[]>([])
const mustRefresh = ref(false)
const conflict = ref(false)
let sequence = 0
let mounted = true
onBeforeUnmount(() => { mounted = false; sequence++ })

const currentRows = computed(() => rows.value.filter(row => row.category === category.value))
function same(a: AssignmentOperation, b: AssignmentOperation) {
  return a.schedule_product_id === b.schedule_product_id && a.work_item_id === b.work_item_id
}
function operationLabel(op: AssignmentOperation) {
  return [...new Set([op.operation_name, op.display_name].filter(Boolean))].join(' · ')
}
function hasOperation(id: string, op: AssignmentOperation) {
  return currentRows.value.some(row => row.person.id === id && same(row.operation, op))
}
const changes = computed(() => groups.filter(group => !committed.value.includes(group.category)).flatMap(group => {
  const edits: EmployeeAssignmentChange[] = []
  for (const person of group.employees) {
    const mine = rows.value.filter(row => row.category === group.category && row.person.id === person.id)
    const change: EmployeeAssignmentChange = { employee_id: person.id, etag: person.etag, add: [], remove: [] }
    for (const { operation, line } of mine) {
      const original = person.assignments.find(item => same(operation, item))
      if (original && original.production_line === line) continue
      change.add.push({ schedule_product_id: operation.schedule_product_id, work_item_id: operation.work_item_id,
        ...(line === null ? {} : { production_line: line }) })
    }
    for (const original of person.assignments) {
      if (!mine.some(row => same(row.operation, original))) {
        change.remove.push({ schedule_product_id: original.schedule_product_id, work_item_id: original.work_item_id })
      }
    }
    if (change.add.length || change.remove.length) edits.push(change)
  }
  return edits.length ? [{ category: group.category, changes: edits }] : []
}))
const needsLine = computed(() => changes.value.some(group => group.category === 'ASSEMBLY'
  && group.changes.some(change => change.add.some(item => !item.production_line))))
const savedAssignmentTask = computed(() => {
  if (!operations.value.length || loadState.value || changes.value.length || lookupError.value || saveError.value) return undefined
  const group = groups.find(item => item.category === category.value)
  const allSaved = group && operations.value.every(op => op.schedule_product_id === product.value?.schedule_product_id &&
    group.employees.every(person => person.assignments.some(item => same(item, op) &&
      (category.value !== 'ASSEMBLY' || item.production_line !== null))))
  return allSaved ? product.value?.task_number : undefined
})

function showProducts(next = category.value) {
  sequence++
  category.value = next
  step.value = 'products'
  keyword.value = lookupError.value = ''
  products.value = props.boards[next]?.products ?? []
  hasMore.value = props.boards[next]?.has_more_products ?? false
  loadState.value = false
}
function showEdit(next = category.value) {
  sequence++
  category.value = next
  loadState.value = false
  lookupError.value = ''
  step.value = 'edit'
}
async function lookup(selected?: AssignmentProduct) {
  const ticket = ++sequence
  loadState.value = true
  lookupError.value = ''
  if (selected) {
    step.value = 'operations'
    product.value = selected
    picked.value = []
    operations.value = []
  } else {
    products.value = []
    hasMore.value = false
  }
  try {
    const board = await fetchEmployeeAssignments(category.value, selected
      ? { schedule_product_id: selected.schedule_product_id } : { search: keyword.value.trim() })
    if (ticket !== sequence) return
    if (selected) operations.value = board.operations.filter(item => item.status === 'IN_PROGRESS' && item.workshop_id === props.people[0]?.workshop_id)
    else { products.value = board.products; hasMore.value = board.has_more_products }
  } catch (error) {
    if (ticket === sequence) lookupError.value = errorMessage(error, '读取派工选项失败，请重试')
  } finally {
    if (ticket === sequence) loadState.value = false
  }
}
function addPicked() {
  const group = groups.find(item => item.category === category.value)!
  for (const person of group.employees) {
    for (const operation of operations.value.filter(op => picked.value.includes(op.work_item_id))) {
      if (hasOperation(person.id, operation)) continue
      const previous = person.assignments.find(item => same(operation, item))
      rows.value.push({ category: group.category, person, operation, line: previous?.production_line ?? null })
    }
  }
  showEdit()
}
function close() { if (!saving.value) emit('close', mustRefresh.value) }
async function save() {
  if (saving.value || conflict.value || needsLine.value || !changes.value.length) return
  saving.value = true
  saveError.value = ''
  try {
    for (const input of changes.value) {
      if (!mounted) return
      category.value = input.category
      await saveEmployeeAssignments(input)
      committed.value.push(input.category)
      mustRefresh.value = true
    }
    if (mounted) emit('saved')
  } catch (error) {
    mustRefresh.value = true
    conflict.value = isAxiosError(error) && [409, 412, 428].includes(error.response?.status ?? 0)
    saveError.value = names[category.value] + '：' + errorMessage(error, '派工保存失败，请重试')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <VanPopup :show="true" position="bottom" round teleport="body" safe-area-inset-bottom class="assignment-editor"
    aria-label="调整员工派工" aria-modal="true" :close-on-click-overlay="false" @keydown.esc="close">
    <header>
      <h2>{{ step === 'products' ? '选择生产任务' : step === 'operations' ? '选择工序' : '调整派工' }}</h2>
      <button type="button" :disabled="saving" @click="close">关闭</button>
    </header>
    <p class="people">{{ people.map(person => person.name).join('、') }}</p>
    <nav v-if="groups.length > 1 && step !== 'operations'" aria-label="派工类别">
      <button v-for="group in groups" :key="group.category" type="button" :aria-pressed="category === group.category"
        :disabled="saving || committed.includes(group.category)" @click="step === 'edit' ? showEdit(group.category) : showProducts(group.category)">
        {{ names[group.category] }}
      </button>
    </nav>
    <div class="editor-body">
      <template v-if="step === 'products'">
        <form class="product-search" @submit.prevent="lookup()">
          <input v-model="keyword" type="search" aria-label="生产任务单号或产品" placeholder="生产任务单号或产品" maxlength="200" enterkeyhint="search">
          <VanButton native-type="submit" size="small">搜索</VanButton>
        </form>
        <button v-for="item in products" :key="item.schedule_product_id" type="button" class="product"
          @click="lookup(item)"><strong>{{ item.task_number }}</strong><span>{{ item.product_name }}</span></button>
        <p v-if="!loadState && !lookupError && !products.length">没有找到可派工的生产任务</p>
        <p v-if="hasMore" class="muted">输入任务单号或产品名可查找更多订单</p>
      </template>
      <template v-else-if="step === 'operations'">
        <p :data-saved-assignment-task="savedAssignmentTask"><strong>{{ product?.task_number }}</strong> · {{ product?.product_name }}</p>
        <label v-for="op in operations" :key="op.work_item_id" class="operation">
          <input v-if="people.every(person => hasOperation(person.id, op))" type="checkbox" checked disabled>
          <input v-else v-model="picked" type="checkbox" :value="op.work_item_id">
          <span>{{ operationLabel(op) }}</span>
          <small>{{ op.required_quantity === null ? '—' : quantityText(op.required_quantity) + ' ' + op.unit }}</small>
        </label>
        <p v-if="!loadState && !lookupError && !operations.length">此产品当前没有可派工的工序</p>
      </template>
      <template v-else>
        <table v-if="currentRows.length" aria-label="待保存的派工明细">
          <thead><tr><th v-if="people.length > 1">员工</th><th>任务单 / 工序</th><th v-if="category === 'ASSEMBLY'">装配线</th><th>操作</th></tr></thead>
          <tbody><tr v-for="row in currentRows" :key="[row.person.id,row.operation.schedule_product_id,row.operation.work_item_id].join(':')">
            <td v-if="people.length > 1">{{ row.person.name }}</td>
            <td><strong>{{ row.operation.task_number }}</strong><small>{{ row.operation.product_name }}</small>{{ operationLabel(row.operation) }}</td>
            <td v-if="category === 'ASSEMBLY'">
              <button v-if="row.operation.status === 'IN_PROGRESS'" type="button" :disabled="saving" class="line"
                :aria-label="row.person.name + '的装配线'" @click="lineRow = row">{{ row.line ? row.line + ' 线' : '选线' }} ▾</button>
              <span v-else>{{ row.line ? row.line + ' 线' : '—' }}</span>
            </td>
            <td><button v-if="row.operation.status === 'IN_PROGRESS'" type="button" :disabled="saving" @click="rows.splice(rows.indexOf(row), 1)">移除</button>
              <span v-else>{{ row.operation.status_display }}</span></td>
          </tr></tbody>
        </table>
        <p v-else>{{ groups.length ? '尚未选择工序' : '当前员工没有可调整的派工类别' }}</p>
        <p v-if="needsLine">请为每位员工选择装配线。</p>
      </template>
      <p v-if="loadState" role="status">正在读取…</p>
      <p v-if="lookupError" role="alert">{{ lookupError }} <button type="button" @click="lookup(step === 'operations' ? product : undefined)">重试</button></p>
    </div>
    <p v-if="saveError" role="alert" class="save-error"><template v-if="committed.length">{{ committed.map(key => names[key]).join('、') }}已保存。 </template>{{ saveError }}</p>
    <footer>
      <template v-if="step === 'edit'">
        <VanButton :disabled="saving || !groups.length || committed.includes(category) || conflict" @click="showProducts()">添加工序</VanButton>
        <VanButton v-if="conflict" type="primary" @click="close">返回刷新</VanButton>
        <VanButton v-else type="primary" :loading="saving" :disabled="!changes.length || needsLine" @click="save">保存派工</VanButton>
      </template>
      <VanButton v-else-if="step === 'products'" @click="showEdit()">返回派工明细</VanButton>
      <template v-else>
        <VanButton @click="showProducts()">重选生产任务</VanButton>
        <VanButton type="primary" :disabled="!picked.length" @click="addPicked">加入派工</VanButton>
      </template>
    </footer>
    <VanActionSheet :show="!!lineRow" title="选择装配线" cancel-text="取消" teleport="body"
      :actions="[1, 2, 3].map(line => ({ name: line + ' 线', value: line }))"
      @select="option => { if (lineRow) lineRow.line = option.value; lineRow = null }" @update:show="show => { if (!show) lineRow = null }" />
  </VanPopup>
</template>

<style scoped>
.assignment-editor { display: flex; flex-direction: column; width: min(100%, 640px); max-height: 88dvh; right: 0; margin-inline: auto; color: var(--mobile-text); }
header, footer, nav, .product-search { display: flex; align-items: center; gap: 8px; }
header, footer { justify-content: space-between; padding: 8px 16px; }
header h2 { margin: 0; font-size: 18px; }
.assignment-editor button:not(.van-button) { border: 0; background: transparent; font: inherit; color: var(--mobile-primary); min-height: 44px; }
.people, nav, .save-error { margin: 0; padding: 0 16px 8px; }
.people { max-height: 3.5em; overflow: auto; overflow-wrap: anywhere; color: var(--mobile-muted); }
nav button[aria-pressed=true] { font-weight: 700; box-shadow: inset 0 -2px var(--mobile-primary); }
.editor-body { min-height: 120px; overflow: auto; overscroll-behavior: contain; padding: 0 16px; }
.product-search { padding: 8px 0; }
.product-search input { min-width: 0; flex: 1; padding: 10px; border: 1px solid var(--mobile-border); border-radius: 8px; font: inherit; }
.product, .operation { width: 100%; display: flex; gap: 10px; align-items: center; padding: 10px 0; text-align: left; border-bottom: 1px solid var(--mobile-border); }
.product strong { flex-shrink: 0; }
.product span, .operation span { min-width: 0; overflow-wrap: anywhere; color: var(--mobile-text); }
.operation input { width: 20px; height: 20px; accent-color: var(--mobile-primary); }
.operation small { margin-left: auto; white-space: nowrap; }
table { width: 100%; border-collapse: collapse; font-size: 14px; text-align: left; }
th, td { padding: 5px 4px; border-bottom: 1px solid var(--mobile-border); overflow-wrap: anywhere; }
th { color: var(--mobile-muted); white-space: nowrap; }
td small { display: block; color: var(--mobile-muted); }
td button { padding-inline: 2px; white-space: nowrap; }
.muted, .operation small { color: var(--mobile-muted); }
.save-error { color: var(--van-danger-color); }
footer { border-top: 1px solid var(--mobile-border); }
footer .van-button { flex: 1; }
</style>
