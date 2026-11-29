<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Empty as VanEmpty, Icon as VanIcon, Loading as VanLoading, showSuccessToast } from 'vant'
import 'vant/es/empty/style'
import 'vant/es/loading/style'
import 'vant/es/toast/style'
import WorkshopMenu from '@/components/WorkshopMenu.vue'
import EmployeeAssignmentEditor from '@/components/EmployeeAssignmentEditor.vue'
import { fetchEmployeeAssignmentBoards } from '@/api/employeeAssignments'
import { useAuthStore } from '@/stores/auth'
import type { AssignmentEmployee, EmployeeAssignmentBoard, PlanCategory } from '@/types/employeeAssignments'
import { canViewEmployeeAssignments } from '@/utils/employeeAssignments'
import { errorMessage } from '@/utils/errors'
import { displayQuantity } from '@/utils/planDisplay'

const auth = useAuthStore()
const allowed = computed(() => canViewEmployeeAssignments(auth.hasPermission))
const boards = ref<Partial<Record<PlanCategory, EmployeeAssignmentBoard>>>({})
const loading = ref(false)
const failure = ref('')
const workshopId = ref('')
const batch = ref(false)
const checked = ref<string[]>([])
const editing = ref<AssignmentEmployee[]>([])
let request: AbortController | undefined

const categories = computed(() => Object.keys(boards.value) as PlanCategory[])
const employees = computed(() => {
  const people = new Map<string, AssignmentEmployee>()
  for (const category of categories.value) {
    for (const person of boards.value[category]!.employees) {
      const existing = people.get(person.id)
      if (existing) {
        existing.assignments.push(...person.assignments)
        existing.can_manage ||= person.can_manage
      } else people.set(person.id, { ...person, assignments: [...person.assignments] })
    }
  }
  for (const person of people.values()) {
    person.assignments.sort((a, b) => Number(b.status === 'IN_PROGRESS') - Number(a.status === 'IN_PROGRESS'))
  }
  return [...people.values()]
})
const workshops = computed(() => [...new Map(employees.value.map(person => [person.workshop_id, person.workshop_name]))])
const workshop = computed(() => workshops.value.find(([id]) => id === workshopId.value) ?? workshops.value[0])
const visible = computed(() => employees.value.filter(person => person.workshop_id === workshop.value?.[0]))
const selected = computed(() => visible.value.filter(person => checked.value.includes(person.id)))
const editCategories = computed(() => categories.value.filter(category =>
  editing.value.every(person => boards.value[category]!.employees.some(row => row.id === person.id && row.can_manage))))

function resetBatch() {
  batch.value = false
  checked.value = []
}
function changeWorkshop(id: string) {
  workshopId.value = id
  resetBatch()
}
function edit(people: AssignmentEmployee[]) {
  editing.value = people
  resetBatch()
}
function closeEditor(refresh = false) {
  editing.value = []
  if (refresh) void load()
}
function saved() {
  showSuccessToast('派工已保存')
  closeEditor(true)
}
async function load() {
  request?.abort()
  resetBatch()
  editing.value = []
  boards.value = {}
  failure.value = ''
  loading.value = allowed.value
  if (!allowed.value) return
  const current = new AbortController()
  request = current
  try {
    const result = await fetchEmployeeAssignmentBoards(current.signal)
    if (!current.signal.aborted) boards.value = result
  } catch (error) {
    if (!current.signal.aborted) failure.value = errorMessage(error, '员工派工读取失败')
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
watch(allowed, load, { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <div class="work-page assignment-page">
    <header class="dispatch-header">
      <div class="location">
        <div class="menu"><WorkshopMenu active="assignments" /></div>
        <span>{{ workshop?.[1] ?? '车间工作台' }}</span>
        <template v-if="workshop"><span aria-hidden="true">/</span><span>{{ visible.length }} 名员工</span></template>
      </div>
      <div class="headline">
        <h1>员工派工</h1>
        <button v-if="batch" class="cancel-action" @click="resetBatch">取消</button>
        <button v-else-if="visible.some(person => person.can_manage)" class="primary-action" @click="batch = true">批量派工</button>
      </div>
    </header>
    <main :class="{ 'choosing-employees': batch }">
      <VanEmpty v-if="!allowed" description="当前账号没有查看员工派工的权限" />
      <div v-else-if="loading" class="assignment-message"><VanLoading>正在读取员工派工</VanLoading></div>
      <div v-else-if="failure" class="assignment-message" role="alert">
        {{ failure }} <button class="action-link" @click="load">重新加载</button>
      </div>
      <VanEmpty v-else-if="!visible.length" description="暂无可查看的车间员工" />
      <template v-else>
        <nav v-if="workshops.length > 1" class="workshops" aria-label="选择车间">
          <button v-for="[id, name] in workshops" :key="id" class="action-link" :aria-pressed="id === workshop?.[0]"
            @click="changeWorkshop(id)">{{ name }}</button>
        </nav>
        <section v-for="person in visible" :key="person.id" :aria-label="person.name" class="worker">
          <div class="employee-heading">
            <div class="employee-name">
              <label v-if="batch && person.can_manage">
                <input v-model="checked" type="checkbox" :value="person.id" :aria-label="`选择${person.name}`" />
                <strong>{{ person.name }}</strong>
              </label>
              <strong v-else>{{ person.name }}</strong>
              <span v-if="!person.assignments.length">未派工</span>
            </div>
            <button v-if="!batch && person.can_manage" class="edit-action"
              :aria-label="person.assignments.length ? `调整${person.name}的派工` : `派工给${person.name}`"
              @click="edit([person])">
              <VanIcon :name="person.assignments.length ? 'edit' : 'plus'" aria-hidden="true" />
              {{ person.assignments.length ? '调整' : '派工' }}
            </button>
          </div>
          <div v-if="person.assignments.length" class="layer">
            <table :aria-label="`${person.name}的工序`">
              <colgroup><col class="task-col" /><col class="product-col" /><col class="spec-col" /><col class="color-col" /></colgroup>
              <tbody v-for="job in person.assignments" :key="`${job.schedule_product_id}:${job.work_item_id}`">
                <tr class="identity">
                  <td aria-label="生产任务单号"><b>{{ job.task_number }}</b></td>
                  <td aria-label="产品">{{ job.product_base_name }}<small v-if="job.product_line_number" class="part">第 {{ job.product_line_number }} 行</small></td>
                  <td aria-label="规格">{{ job.product_specification || '—' }}</td>
                  <td aria-label="颜色">{{ job.product_color || '—' }}</td>
                </tr>
                <tr class="measures">
                  <td aria-label="工序 / 产线"><span class="operation">{{ job.operation_name }}</span><span v-if="job.production_line" class="line">{{ job.production_line }} 线</span></td>
                  <td aria-label="订单要求"><span class="number">{{ displayQuantity(job.order_quantity) }}</span><span class="unit">{{ job.order_unit }}</span></td>
                  <td aria-label="工序总需"><span class="number">{{ displayQuantity(job.required_quantity) }}</span><span v-if="job.required_quantity !== null" class="unit">{{ job.unit }}</span></td>
                  <td aria-label="本人已完成" class="personal" :class="{ active: job.status === 'IN_PROGRESS' }">
                    <span class="number">{{ displayQuantity(job.employee_quantity) }}</span><span class="unit">{{ job.unit }}</span>
                    <span class="status">{{ job.status_display }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </main>
    <footer v-if="batch" class="batch-footer">
      <span>已选 {{ selected.length }} 人</span>
      <button class="primary-action" :disabled="!selected.length" @click="edit(selected)">下一步</button>
    </footer>
    <EmployeeAssignmentEditor v-if="editing.length" :categories="editCategories" :people="editing" :boards="boards"
      @close="closeEditor" @saved="saved" />
  </div>
</template>

<style scoped>
.assignment-page {
  --ink: #172637; --sub: #536377; --rule: #dbe3eb; --group: #f2f5f8; --accent: #174fb5;
  --headline-height: 37px;
  color: var(--ink); background: #fff; font-size: 14px; line-height: 1.42; font-variant-numeric: tabular-nums;
}
.dispatch-header { position: sticky; top: 0; z-index: 3; padding: calc(18px + env(safe-area-inset-top)) 18px 15px; border-bottom: 1px solid var(--rule); background: #fff; }
.location, .headline, .employee-heading, .employee-name, .employee-name label, .edit-action, .batch-footer, .workshops { display: flex; align-items: center; gap: 8px; }
.location { gap: 7px; height: 18px; color: var(--sub); font-size: 12px; }
.menu { position: relative; width: 16px; height: 18px; }
.menu :deep(.menu-trigger) { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); color: var(--sub); }
.menu :deep(.van-icon) { font-size: 16px !important; }
.headline { margin-top: 6px; min-height: var(--headline-height); }
.headline, .employee-heading, .batch-footer { justify-content: space-between; }
.headline h1 { margin: 0; font-size: 26px; font-weight: 680; letter-spacing: -.6px; }
.primary-action, .cancel-action { border: 0; border-radius: 8px; padding: 8px 12px; font-size: 13px; font-weight: 600; white-space: nowrap; }
.primary-action { background: #2057b6; color: #fff; }
.cancel-action { background: var(--group); color: var(--accent); }
.primary-action:disabled { opacity: .45; }
.workshops { overflow-x: auto; padding-inline: 10px; }
.workshops button { flex-shrink: 0; }
.workshops [aria-pressed="true"] { text-decoration: underline; text-underline-offset: 5px; }
.worker + .worker { border-top: 5px solid var(--group); }
.employee-heading { min-height: 49px; padding: 10px 17px 6px; }
.employee-name { min-width: 0; flex-wrap: wrap; }
.employee-name strong { font-size: 17px; font-weight: 650; overflow-wrap: anywhere; }
.employee-name > span { font-size: 12px; color: var(--sub); }
.employee-name input { margin: 0; width: 17px; height: 17px; accent-color: var(--accent); }
.edit-action { padding: 6px 0 6px 8px; border: 0; gap: 5px; background: transparent; color: var(--accent); white-space: nowrap; font-size: 13px; }
.edit-action .van-icon { font-size: 14px; }
.layer { padding: 0 16px 8px; }
table { --grid-line: 1px solid #e1e1e1; width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; border-top: var(--grid-line); border-left: var(--grid-line); }
.task-col { width: 26%; } .product-col { width: 25%; } .spec-col { width: 26%; } .color-col { width: 23%; }
td { padding: 6px; border-right: var(--grid-line); border-bottom: var(--grid-line); text-align: center; vertical-align: middle; overflow-wrap: anywhere; }
.identity td { font-size: 13px; }
.identity b { display: block; font: 650 15px/1.42 Arial, "Microsoft YaHei", sans-serif; letter-spacing: .15px; }
.status { display: block; margin-top: 2px; font-size: 11.5px; font-weight: 500; color: var(--sub); }
.personal.active .status { color: #0f6a59; }
.operation { font-size: 13px; font-weight: 500; }
.line, .part { color: var(--sub); font-size: 12px; }
.line { margin-left: 4px; white-space: nowrap; }
.part { display: block; }
.number { font: 500 17px/1.3 Arial, sans-serif; font-variant-numeric: tabular-nums; }
.unit { color: var(--sub); margin-left: 2px; font-size: 11.5px; }
.personal .number { font-weight: 700; }
.personal.active .number { color: var(--accent); }
.choosing-employees { padding-bottom: calc(72px + env(safe-area-inset-bottom)); }
.batch-footer { position: fixed; z-index: 4; bottom: 0; left: 50%; transform: translateX(-50%); width: min(100%, 640px); background: #fff; border-top: 1px solid var(--rule); padding: 11px 16px max(11px, env(safe-area-inset-bottom)); }
.assignment-message { padding: 24px 8px; text-align: center; }
@media (max-width: 350px) {
  .dispatch-header { padding-inline: 12px; } .employee-heading { padding-inline: 10px; } .layer { padding-inline: 9px; }
  td { padding-inline: 4px; }
}
@media (pointer: coarse) {
  .assignment-page { --headline-height: 44px; }
  .dispatch-header button, .employee-heading button, .employee-name label, .batch-footer button { min-height: 44px; }
}
</style>
