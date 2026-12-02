<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchEmployeeAssignmentBoards } from '@/api/employeeAssignments'
import { createPunchReportSession, type LocalPunchSession } from '@/api/localPunchTrial'
import { useAuthStore } from '@/stores/auth'
import { canViewEmployeeAssignments } from '@/utils/employeeAssignments'
import { errorMessage } from '@/utils/errors'
import Punch from '../pages/attendance/punch.vue'

const auth = useAuthStore()
const allowed = computed(() => canViewEmployeeAssignments(auth.hasPermission) && auth.hasPermission('workshop_reporting.add_workreport'))
type Person = { id: string; name: string; workshop: string; hasJobs: boolean }
const people = ref<Person[]>([])
const chosen = ref('')
const preview = ref<LocalPunchSession>()
const loading = ref(false)
const failure = ref('')
let request: AbortController | undefined

async function readPeople(signal: AbortSignal) {
  const boards = await fetchEmployeeAssignmentBoards(signal)
  const all = new Map<string, Person>()
  for (const board of Object.values(boards)) {
    for (const person of board.employees) {
      if (!person.can_manage) continue
      const row = all.get(person.id) ?? { id: person.id, name: person.name, workshop: person.workshop_name, hasJobs: false }
      row.hasJobs ||= person.assignments.some(job => job.status === 'IN_PROGRESS')
      all.set(row.id, row)
    }
  }
  return [...all.values()].sort((a, b) => Number(b.hasJobs) - Number(a.hasJobs)
    || a.workshop.localeCompare(b.workshop, 'zh-CN') || a.name.localeCompare(b.name, 'zh-CN'))
}

async function refresh() {
  request?.abort()
  const controller = new AbortController()
  request = controller
  preview.value = undefined
  people.value = []
  failure.value = ''
  loading.value = allowed.value
  if (!allowed.value) return
  try {
    const list = await readPeople(controller.signal)
    if (controller.signal.aborted) return
    people.value = list
    if (!list.some(person => person.id === chosen.value)) chosen.value = ''
  } catch (error) {
    if (!controller.signal.aborted) failure.value = errorMessage(error, '员工派工读取失败')
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

function enter() {
  const person = people.value.find(row => row.id === chosen.value)
  if (!person || !request) return
  preview.value = createPunchReportSession(person.name, { employeeId: person.id, signal: request.signal })
}
watch([() => auth.generation, allowed], () => { chosen.value = ''; void refresh() }, { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <Punch v-if="preview" :preview="preview" @exit-preview="refresh" />
  <main v-else class="preview-picker">
    <header><h1>员工报工体验</h1><button v-if="allowed" type="button" class="refresh" :disabled="loading" @click="refresh">刷新派工</button></header>
    <p>选择员工填写下班报工，提交后可在本地「今日报工记录」核实。</p>
    <p v-if="!allowed" role="alert">当前账号需要同时拥有派工查看和报工提交权限。</p>
    <p v-else-if="loading" role="status">正在读取员工派工…</p>
    <p v-else-if="failure" role="alert">{{ failure }}</p>
    <p v-else-if="!people.length" role="status">暂无可代报工的车间员工。</p>
    <form v-else @submit.prevent="enter">
      <label for="preview-employee">体验员工</label>
      <select id="preview-employee" v-model="chosen" required>
        <option value="" disabled>请选择员工</option>
        <option v-for="person in people" :key="person.id" :value="person.id">
          {{ person.workshop }} · {{ person.name }}{{ person.hasJobs ? '' : '（暂无进行中派工）' }}
        </option>
      </select>
      <button type="submit" class="enter" :disabled="!chosen">进入下班报工</button>
    </form>
  </main>
</template>

<style scoped>
.preview-picker { box-sizing: border-box; max-width: 480px; margin: 0 auto; padding: 28px 20px; color: #172c38; }
header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
h1 { margin: 0; font-size: 23px; }
p { margin: 14px 0 24px; color: #526474; font-size: 14px; line-height: 1.65; }
p[role="alert"] { color: #943721; }
form { display: grid; gap: 10px; }
label { font-size: 15px; font-weight: 600; }
select, button { font: inherit; }
select { width: 100%; height: 46px; padding: 0 9px; border: 1px solid #bac6ce; border-radius: 7px; color: inherit; background: white; }
.refresh { padding: 10px 0 10px 8px; border: none; background: transparent; color: #236a52; font-size: 14px; }
.enter { margin-top: 8px; min-height: 46px; border: none; border-radius: 7px; color: white; background: #23624e; font-weight: 600; }
button:disabled { opacity: .48; }
</style>
