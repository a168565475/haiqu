<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  ElButton,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElSwitch,
  ElTag,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import * as api from '@/api/attendance'
import type { AttendanceRuleOption, RuleScheduleItem, ScheduleDay } from '@/types/attendance'
import { monthLabel } from './attendancePresentation'

const props = defineProps<{ modelValue: boolean; month: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const loading = ref(false)
const saving = ref(false)
const deleting = ref(false)

const items = ref<RuleScheduleItem[]>([])
const departmentOptions = ref<string[]>([])
const wecomRules = ref<AttendanceRuleOption[]>([])
const activeId = ref<string>('__new__')
const selectedDate = ref('')
const selectedWeComRuleId = ref('')

const startTime = ref('08:00')
const endTime = ref('17:00')
const weekdays = ref<number[]>([1, 2, 3, 4, 5, 6])

const draft = reactive({
  id: '' as string,
  name: '',
  is_default: false,
  departments: [] as string[],
  days: [] as ScheduleDay[],
  source_rule_id: null as number | null,
  source_rule_name: '',
})

function monthDates(month: string): string[] {
  const [y, m] = month.split('-').map(Number) as [number, number]
  const count = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return Array.from({ length: count }, (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)
}

function buildDaysFromWeekdays(month: string, wkSet: Set<number>, startSec: number, endSec: number): ScheduleDay[] {
  return monthDates(month).map(d => {
    const wk = new Date(`${d}T00:00:00Z`).getUTCDay() || 7
    return wkSet.has(wk)
      ? { date: d, kind: 'WORK', periods: [{ start_sec: startSec, end_sec: endSec }] }
      : { date: d, kind: 'REST', periods: [] }
  })
}

function toSeconds(hhmm: string): number | null {
  const m = /^(\d{2}):(\d{2})$/.exec(hhmm)
  if (!m) return null
  const h = Number(m[1]), mi = Number(m[2])
  return h <= 23 && mi <= 59 ? h * 3600 + mi * 60 : null
}

function timeText(sec: number): string {
  return `${String(Math.floor(sec / 3600)).padStart(2, '0')}:${String(Math.floor((sec % 3600) / 60)).padStart(2, '0')}`
}

function dayLabel(kind: ScheduleDay['kind']): string {
  return kind === 'WORK' ? '工作' : kind === 'REST' ? '休息' : '未设置'
}

const calendarDays = computed(() => {
  const offset = (new Date(`${props.month}-01T00:00:00Z`).getUTCDay() + 6) % 7
  return [...Array.from<null>({ length: offset }).fill(null), ...draft.days]
})

const selectedDay = computed(() => draft.days.find(d => d.date === selectedDate.value) ?? null)
const workCount = computed(() => draft.days.filter(d => d.kind === 'WORK').length)
const restCount = computed(() => draft.days.filter(d => d.kind === 'REST').length)

function selectExisting(item: RuleScheduleItem) {
  activeId.value = item.id
  draft.id = item.id
  draft.name = item.name
  draft.is_default = item.is_default
  draft.departments = [...item.departments]
  draft.days = JSON.parse(JSON.stringify(item.days)) as ScheduleDay[]
  draft.source_rule_id = item.source_rule_id
  draft.source_rule_name = item.source_rule_name
  selectedWeComRuleId.value = item.source_rule_id ? String(item.source_rule_id) : ''
  const firstWork = draft.days.find(d => d.kind === 'WORK' && d.periods.length)
  if (firstWork?.periods[0]) {
    startTime.value = timeText(firstWork.periods[0].start_sec)
    endTime.value = timeText(firstWork.periods[0].end_sec)
  }
  selectedDate.value = draft.days[0]?.date ?? ''
}

function startNewRule(defaultName = '') {
  activeId.value = '__new__'
  draft.id = ''
  draft.name = defaultName || (items.value.length === 0 ? '全厂默认排班' : `排班规则 ${items.value.length + 1}`)
  draft.is_default = items.value.length === 0
  draft.departments = []
  draft.source_rule_id = null
  draft.source_rule_name = ''
  selectedWeComRuleId.value = ''
  startTime.value = '08:00'
  endTime.value = '17:00'
  weekdays.value = [1, 2, 3, 4, 5, 6]
  draft.days = buildDaysFromWeekdays(props.month, new Set(weekdays.value), 8 * 3600, 17 * 3600)
  selectedDate.value = draft.days[0]?.date ?? ''
}

async function loadData(keepId?: string) {
  if (!props.modelValue) return
  loading.value = true
  try {
    const res = await api.getRuleSchedules(props.month)
    items.value = res.items
    departmentOptions.value = res.department_options
    wecomRules.value = res.wecom_rules
    const target = keepId ? res.items.find(i => i.id === keepId) : res.items[0]
    if (target) {
      selectExisting(target)
    } else if (res.legacy) {
      startNewRule(res.legacy.name)
      draft.days = JSON.parse(JSON.stringify(res.legacy.days)) as ScheduleDay[]
      draft.source_rule_id = res.legacy.source_rule_id
      draft.source_rule_name = res.legacy.source_rule_name
      selectedDate.value = draft.days[0]?.date ?? ''
    } else {
      startNewRule()
    }
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    loading.value = false
  }
}

function applyWeComRule() {
  const rule = wecomRules.value.find(r => String(r.id) === selectedWeComRuleId.value)
  if (!rule) return
  if (!rule.can_import) {
    ElMessage.warning(rule.reason || '该企微规则暂不可直接导入')
    return
  }
  draft.days = JSON.parse(JSON.stringify(rule.days)) as ScheduleDay[]
  draft.source_rule_id = rule.id
  draft.source_rule_name = rule.name
  if (!draft.id && (!draft.name || draft.name.startsWith('排班规则') || draft.name === '全厂默认排班')) {
    draft.name = rule.name
  }
  const firstWork = draft.days.find(d => d.kind === 'WORK' && d.periods.length)
  if (firstWork?.periods[0]) {
    startTime.value = timeText(firstWork.periods[0].start_sec)
    endTime.value = timeText(firstWork.periods[0].end_sec)
  }
  ElMessage.success(`已套用企微规则「${rule.name}」，可继续在下方日历点击调整节假日`)
}

function applyPreset(kind: 'single' | 'double' | 'custom') {
  const s = toSeconds(startTime.value)
  const e = toSeconds(endTime.value)
  if (s === null || e === null || s >= e) {
    ElMessage.warning('下班时间必须晚于上班时间')
    return
  }
  if (kind === 'single') weekdays.value = [1, 2, 3, 4, 5, 6]
  if (kind === 'double') weekdays.value = [1, 2, 3, 4, 5]
  if (!weekdays.value.length) {
    ElMessage.warning('请至少勾选一个工作日')
    return
  }
  draft.days = buildDaysFromWeekdays(props.month, new Set(weekdays.value), s, e)
}

function toggleDay(day: ScheduleDay) {
  selectedDate.value = day.date
}

function setDayKind(day: ScheduleDay, kind: 'WORK' | 'REST') {
  if (kind === 'REST') {
    day.kind = 'REST'
    day.periods = []
    return
  }
  const s = toSeconds(startTime.value) ?? 8 * 3600
  const e = toSeconds(endTime.value) ?? 17 * 3600
  day.kind = 'WORK'
  day.periods = [{ start_sec: s, end_sec: e > s ? e : s + 3600 }]
}

function updateDayPeriod(day: ScheduleDay, side: 'start_sec' | 'end_sec', value: string) {
  const sec = toSeconds(value)
  if (sec === null || !day.periods[0]) return
  day.periods[0][side] = sec
}

async function saveCurrent() {
  if (saving.value) return
  if (!draft.name.trim()) {
    ElMessage.warning('请填写规则名称（例如：车间生产班、职能行政班）')
    return
  }
  if (!draft.is_default && draft.departments.length === 0) {
    ElMessage.warning('请至少选择一个适用部门，或勾选「作为其余部门默认规则」')
    return
  }
  saving.value = true
  try {
    const payload = {
      month: props.month,
      name: draft.name.trim(),
      is_default: draft.is_default,
      departments: draft.departments,
      days: draft.days,
      source_rule_id: draft.source_rule_id,
      source_rule_name: draft.source_rule_name,
    }
    const saved = draft.id
      ? await api.updateRuleSchedule(draft.id, payload)
      : await api.createRuleSchedule(payload)
    ElMessage.success(`已保存「${saved.name}」的 ${props.month} 排班`)
    emit('saved')
    await loadData(saved.id)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    saving.value = false
  }
}

async function removeCurrent() {
  if (!draft.id || deleting.value) return
  try {
    await ElMessageBox.confirm(`确认删除 ${props.month} 的排班规则「${draft.name}」吗？`, '删除确认', {
      type: 'warning',
    })
  } catch {
    return
  }
  deleting.value = true
  try {
    await api.deleteRuleSchedule(draft.id)
    ElMessage.success('已删除该排班规则')
    emit('saved')
    await loadData()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    deleting.value = false
  }
}

watch(
  () => [props.modelValue, props.month] as const,
  ([open]) => {
    if (open) void loadData()
  },
  { immediate: true },
)
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    :title="`${monthLabel(month)} · 按部门排班与节假日设置`"
    :width="820"
    height="auto"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="loading" class="rs-loading">正在读取 {{ month }} 排班规则…</div>
    <div v-else class="rs-body">
      <!-- 顶部规则列表 -->
      <div class="rs-tabs">
        <button
          v-for="item in items"
          :key="item.id"
          type="button"
          class="rs-tab"
          :class="{ 'is-active': activeId === item.id }"
          @click="selectExisting(item)"
        >
          <span>{{ item.name }}</span>
          <ElTag v-if="item.is_default" size="small" type="success" effect="plain">默认</ElTag>
          <span v-else-if="item.departments.length" class="tab-dept-cnt">{{ item.departments.length }}部门</span>
        </button>
        <ElButton size="small" type="primary" plain @click="startNewRule()">+ 新建排班规则</ElButton>
      </div>

      <!-- 规则基本属性：名称 + 适用部门 + 导入企微规则 -->
      <div class="rs-meta">
        <div class="meta-row">
          <label class="meta-field" style="flex: 0 0 210px">
            <span>规则名称</span>
            <ElInput v-model="draft.name" size="small" placeholder="例如：车间生产班 / 职能行政班" maxlength="100" />
          </label>
          <label class="meta-field" style="flex: 1">
            <span>生效部门（可多选，不选则仅作为默认规则）</span>
            <ElSelect
              v-model="draft.departments"
              multiple
              filterable
              allow-create
              default-first-option
              collapse-tags
              collapse-tags-tooltip
              size="small"
              placeholder="选择该规则生效的部门"
              style="width: 100%"
            >
              <ElOption v-for="d in departmentOptions" :key="d" :label="d" :value="d" />
            </ElSelect>
          </label>
          <div class="meta-switch">
            <span>其余部门默认</span>
            <ElSwitch v-model="draft.is_default" />
          </div>
        </div>

        <div class="meta-row meta-presets">
          <div class="preset-group">
            <span class="meta-label">套用企微规则：</span>
            <ElSelect v-model="selectedWeComRuleId" size="small" clearable placeholder="选择已存企微规则" style="width: 170px">
              <ElOption
                v-for="r in wecomRules"
                :key="r.id"
                :label="r.name"
                :value="String(r.id)"
                :disabled="!r.can_import"
              />
            </ElSelect>
            <ElButton size="small" :disabled="!selectedWeComRuleId" @click="applyWeComRule">一键套用</ElButton>
          </div>

          <div class="preset-group">
            <span class="meta-label">上下班：</span>
            <input v-model="startTime" type="time" class="time-inp">
            <span>~</span>
            <input v-model="endTime" type="time" class="time-inp">
            <ElButton size="small" @click="applyPreset('single')">一键单休(周日休)</ElButton>
            <ElButton size="small" @click="applyPreset('double')">一键双休(周六日休)</ElButton>
          </div>
        </div>
      </div>

      <!-- 日历 + 右侧当日编辑 -->
      <div class="rs-grid-layout">
        <section class="rs-calendar">
          <div class="cal-head">
            <strong>{{ monthLabel(month) }} · {{ draft.name || '未命名规则' }}</strong>
            <span class="cal-summary">
              <b class="txt-work">工作 {{ workCount }} 天</b> / <b class="txt-rest">休息 {{ restCount }} 天</b>
            </span>
          </div>
          <div class="weekdays">
            <span v-for="w in ['一', '二', '三', '四', '五', '六', '日']" :key="w">{{ w }}</span>
          </div>
          <div class="cal-grid">
            <template v-for="(day, idx) in calendarDays" :key="day?.date ?? `b-${idx}`">
              <button
                v-if="day"
                type="button"
                class="cal-day"
                :class="`kind-${day.kind.toLowerCase()}`"
                :aria-pressed="selectedDate === day.date"
                @click="toggleDay(day)"
                @dblclick="setDayKind(day, day.kind === 'WORK' ? 'REST' : 'WORK')"
              >
                <span class="day-num">{{ Number(day.date.slice(-2)) }}</span>
                <span class="day-pill" :class="`pill-${day.kind.toLowerCase()}`">{{ dayLabel(day.kind) }}</span>
              </button>
              <span v-else />
            </template>
          </div>
          <p class="cal-tip">提示：单击选中某天在右侧改工作/休息或时段，<strong>双击日期格子</strong>可直接快速切换「工作 ↔ 休息」。</p>
        </section>

        <aside v-if="selectedDay" class="rs-side">
          <h4>{{ selectedDay.date }}</h4>
          <div class="side-modes">
            <ElButton
              size="small"
              :type="selectedDay.kind === 'WORK' ? 'success' : 'default'"
              @click="setDayKind(selectedDay, 'WORK')"
            >
              设为工作日
            </ElButton>
            <ElButton
              size="small"
              :type="selectedDay.kind === 'REST' ? 'danger' : 'default'"
              @click="setDayKind(selectedDay, 'REST')"
            >
              设为休息/节假日
            </ElButton>
          </div>

          <div v-if="selectedDay.kind === 'WORK' && selectedDay.periods[0]" class="side-times">
            <label>
              <span>当日上班时间</span>
              <input
                type="time"
                class="time-inp"
                :value="timeText(selectedDay.periods[0].start_sec)"
                @change="updateDayPeriod(selectedDay, 'start_sec', ($event.target as HTMLInputElement).value)"
              >
            </label>
            <label>
              <span>当日下班时间</span>
              <input
                type="time"
                class="time-inp"
                :value="timeText(selectedDay.periods[0].end_sec)"
                @change="updateDayPeriod(selectedDay, 'end_sec', ($event.target as HTMLInputElement).value)"
              >
            </label>
          </div>
          <p v-else class="side-rest-note">该日设为休息/节假日：员工当天未打卡不算旷工、不扣工资。</p>

          <div class="side-info">
            <div>适用范围：{{ draft.departments.length ? draft.departments.join('、') : (draft.is_default ? '未单独指定规则的全部工厂部门' : '暂未选择部门') }}</div>
            <div v-if="draft.source_rule_name">参考来源：企微「{{ draft.source_rule_name }}」</div>
          </div>
        </aside>
      </div>
    </div>

    <template #footer>
      <div class="rs-footer">
        <ElButton v-if="draft.id" type="danger" plain :loading="deleting" @click="removeCurrent">
          删除此规则
        </ElButton>
        <div class="rs-footer-right">
          <ElButton @click="emit('update:modelValue', false)">关闭</ElButton>
          <ElButton type="primary" :loading="saving" @click="saveCurrent">
            保存「{{ draft.name || '当前规则' }}」
          </ElButton>
        </div>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.rs-loading {
  padding: 36px 0;
  text-align: center;
  color: #64748b;
}

.rs-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 12px;
}

.rs-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.rs-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  background: #fff;
  color: #334155;
  cursor: pointer;
  font: inherit;
}

.rs-tab.is-active {
  border-color: var(--erp-color-brand);
  background: #eff6ff;
  color: var(--erp-color-brand);
  font-weight: 600;
}

.tab-dept-cnt {
  font-size: 11px;
  color: #64748b;
}

.rs-meta {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.meta-row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
}

.meta-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.meta-field > span,
.meta-label {
  font-size: 11px;
  color: #475569;
  white-space: nowrap;
}

.meta-switch {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: #475569;
}

.meta-presets {
  align-items: center;
  justify-content: space-between;
}

.preset-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.time-inp {
  height: 28px;
  padding: 0 6px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  font: inherit;
}

.rs-grid-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 230px;
  gap: 16px;
}

.cal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.cal-summary {
  font-size: 12px;
}

.txt-work { color: #059669; }
.txt-rest { color: #dc2626; }

.weekdays,
.cal-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 5px;
}

.weekdays {
  margin-bottom: 4px;
  text-align: center;
  color: #64748b;
  font-size: 11px;
}

.cal-day {
  height: 58px;
  padding: 4px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  font: inherit;
}

.cal-day.kind-work {
  background: #ecfdf5;
  border-color: #a7f3d0;
}

.cal-day.kind-rest {
  background: #fef2f2;
  border-color: #fecaca;
}

.cal-day.kind-unset {
  background: #f8fafc;
  border-style: dashed;
}

.cal-day[aria-pressed='true'] {
  border-color: var(--erp-color-brand);
  box-shadow: 0 0 0 2px var(--erp-color-brand);
}

.day-num {
  width: 22px;
  height: 22px;
  line-height: 22px;
  border-radius: 50%;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.cal-day.kind-work .day-num { color: #065f46; }
.cal-day.kind-rest .day-num { color: #b91c1c; }
.cal-day[aria-pressed='true'] .day-num { background: var(--erp-color-brand); color: #fff; }

.day-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 34px;
  height: 17px;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
}

.pill-work { background: #10b981; color: #fff; }
.pill-rest { background: #ef4444; color: #fff; }
.pill-unset { background: #e2e8f0; color: #64748b; }

.cal-tip {
  margin: 8px 0 0;
  font-size: 11px;
  color: #64748b;
}

.rs-side {
  padding-left: 16px;
  border-left: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rs-side h4 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.side-modes {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.side-modes :deep(.el-button + .el-button) {
  margin-left: 0;
}

.side-times {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.side-times label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 11px;
  color: #475569;
}

.side-rest-note {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 11px;
  line-height: 1.6;
}

.side-info {
  margin-top: auto;
  padding: 8px 10px;
  border-radius: 6px;
  background: #f8fafc;
  color: #475569;
  font-size: 11px;
  line-height: 1.6;
}

.rs-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.rs-footer-right {
  display: flex;
  gap: 8px;
  margin-left: auto;
}
</style>
