<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { getPunchAssignments, getPunchStatus, submitPunch, type PunchAssignment, type PunchReceipt, type PunchReportLine, type PunchStatus } from '@/api/attendancePunch'
import { createPunchReportSession, type LocalPunchSession } from '@/api/localPunchTrial'
import { useAuthStore } from '@/stores/auth'
import { quantityText } from '@/utils/reporting'
import { errorMessage } from '@/utils/errors'
import { isWeComBrowser, startWeComLogin } from '@/utils/wecom'
import { getCurrentPunchLocation } from '@/utils/wecomLocation'
import morningArt from '@/assets/attendance/morning.webp'
import eveningArt from '@/assets/attendance/evening.webp'

const props = defineProps<{ preview?: LocalPunchSession }>()
const training = !!window.__HQ_TRAINING__
const preview = training ? createPunchReportSession(useAuthStore().user?.employee?.display_name || '员工', 'training') : props.preview
const emit = defineEmits<{ 'exit-preview': [] }>()
const shifts = [{ key: 'morning', label: '上班', icon: 'sun' }, { key: 'evening', label: '下班', icon: 'moon' }] as const
const selected = ref<'morning' | 'evening'>(preview ? 'evening' : 'morning')
const quantityDialog = ref<HTMLDialogElement>()
const assignments = ref<PunchAssignment[] | null>(null)
const displayAssignments = computed(() => {
  const rows = assignments.value || []
  const parts = new Map<string, Set<string>>()
  const key = (row: PunchAssignment) => JSON.stringify([row.task_number, row.product_name, row.operation_name])
  for (const row of rows) {
    const id = key(row)
    if (!parts.has(id)) parts.set(id, new Set())
    parts.get(id)!.add(row.display_name)
  }
  return rows.map(row => {
    const distinguish = parts.get(key(row))!.size > 1 && row.display_name && row.display_name !== row.operation_name
    const label = distinguish ? (row.display_name.includes(row.operation_name) ? row.display_name : row.operation_name + ' · ' + row.display_name) : row.operation_name
    return { ...row, label }
  })
})
const quantities = ref<Record<string, string>>({})
const readingAssignments = ref(false)
const assignmentsError = ref('')
const quantityError = ref('')
const previewNeedsReload = ref(false)
const validQuantity = (value: string | undefined) => /^\d{1,14}$/.test(value ?? '')
const zone = { timeZone: 'Asia/Shanghai' }
const fullClock = new Intl.DateTimeFormat('zh-CN', { ...zone, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })
const dayLabel = new Intl.DateTimeFormat('zh-CN', { ...zone, month: 'long', day: 'numeric' })
const weekday = new Intl.DateTimeFormat('zh-CN', { ...zone, weekday: 'long' })
const inWeCom = isWeComBrowser()
const previousTitle = document.title
const card = ref<HTMLElement>()
let lastTouchY = 0
const status = ref<PunchStatus>()
const receipt = ref<PunchReceipt>()
const receiptTab = ref<typeof selected.value>()
const submittedReportCount = ref(0)
const currentReceipt = computed(() => selected.value === receiptTab.value ? receipt.value : undefined)
const phase = ref<'loading' | 'ready' | 'locating' | 'submitting'>('loading')
const message = ref('')
const refreshRequired = ref(false)
const verificationRequired = ref(false)
const now = ref(new Date())
const clock = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const verificationKey = 'mobile:attendance:wecom-verification'
let timer: number | undefined
let active = true

const locations = computed(() => status.value?.locations || [])
const site = computed(() => receipt.value
  ? locations.value.find(place => place.name === receipt.value!.location)
  : locations.value.length === 1 ? locations.value[0] : undefined)
const title = computed(() => receipt.value?.location || site.value?.name
  || (locations.value.length > 1 ? '可打卡地点' : ''))
const detail = computed(() => site.value?.detail || (locations.value.length > 1 ? locations.value.map(place => place.name).join('、') : ''))
function kindFor(record: PunchStatus['records'][number]) {
  return record.erp_shift ?? shifts.find(shift => record.kind === shift.label || record.kind === shift.label + '打卡')?.key
}
const summaries = computed(() => shifts.map(shift => {
  const rows = (status.value?.records || []).filter(row => kindFor(row) === shift.key)
  const punched = rows.filter(row => !row.exception.includes('未打卡')).at(-1)
  return { ...shift, punched, exception: punched?.exception || rows.at(-1)?.exception || '' }
}))
const current = computed(() => summaries.value[selected.value === 'morning' ? 0 : 1]!)
const displayedRecord = computed(() => currentReceipt.value || current.value.punched)
const otherRecords = computed(() => status.value?.records.filter(row => !kindFor(row)) || [])
const date = computed(() => status.value ? new Date(status.value.date + 'T12:00:00+08:00') : now.value)
const displayTime = computed(() => clock.format(current.value.punched ? new Date(current.value.punched.time) : now.value))
const done = computed(() => !!displayedRecord.value && !status.value?.can_repeat)
const disabled = computed(() => (!preview && !inWeCom) || phase.value !== 'ready' || readingAssignments.value || (!refreshRequired.value && (done.value || !!status.value?.blocked_reason)))
const buttonLabel = computed(() => {
  if (readingAssignments.value) return '正在读取派工'
  if (phase.value === 'loading') return '读取中'
  if (phase.value === 'locating') return '正在定位'
  if (phase.value === 'submitting') return '正在提交'
  if (verificationRequired.value) return '重新验证'
  if (refreshRequired.value) return '重新核对'
  if (selected.value === 'evening' && assignmentsError.value) return '重新读取派工'
  if (training) return '下班打卡'
  if (preview) return '体验' + current.value.label + '打卡'
  if (displayedRecord.value && status.value?.can_repeat) return '再次' + current.value.label + '打卡'
  return '正式打卡'
})

function containDrag(event: TouchEvent) {
  const point = event.touches[0]
  const panel = event.target instanceof Element && event.target.closest('dialog[open]') || card.value
  if (!point || !panel) return
  const delta = point.clientY - lastTouchY
  lastTouchY = point.clientY
  // 旧版企微 WebView 不支持 overscroll-behavior，边缘继续拖动会拉动整个页面。
  if (event.touches.length > 1 || !panel.contains(event.target as Node)
    || panel.scrollHeight <= panel.clientHeight
    || (delta > 0 && panel.scrollTop <= 0)
    || (delta < 0 && panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 1)) {
    event.preventDefault()
  }
}

function reportError(error: unknown) {
  message.value = errorMessage(error)
  if (!inWeCom || !isAxiosError(error) || error.response?.data?.error?.code !== 'PUNCH_WECOM_AUTH_REQUIRED') return
  verificationRequired.value = true
  refreshRequired.value = true
  try {
    // 常规路由会清除登录尝试标记，打卡需单独记录，避免旧会话反复授权。
    if (window.sessionStorage.getItem(verificationKey)) return
    window.sessionStorage.setItem(verificationKey, '1')
    if (startWeComLogin('/attendance/punch')) message.value = '正在验证企业微信身份'
  } catch { message.value = '无法保存授权状态，请重新从企业微信工作台进入' }
}

async function refresh(selectLatest = false) {
  phase.value = 'loading'
  message.value = ''
  refreshRequired.value = false
  verificationRequired.value = false
  try {
    status.value = await getPunchStatus()
    if (selectLatest) {
      const latest = status.value.records.filter(row => kindFor(row) && !row.exception.includes('未打卡')).at(-1)
      if (latest) selected.value = kindFor(latest)!
    }
    try { window.sessionStorage.removeItem(verificationKey) } catch { return }
  } catch (error) {
    status.value = undefined
    refreshRequired.value = true
    reportError(error)
  } finally { phase.value = 'ready' }
}

async function readAssignments() {
  if (readingAssignments.value) return
  readingAssignments.value = true
  assignments.value = null
  quantities.value = {}
  assignmentsError.value = ''
  quantityError.value = ''
  previewNeedsReload.value = false
  try { assignments.value = preview ? await preview.loadAssignments() : await getPunchAssignments() }
  catch (error) {
    assignmentsError.value = errorMessage(error, '派工读取失败，请重试。')
    if (!preview && active && isAxiosError(error) && error.response?.status === 403) reportError(error)
  }
  finally { readingAssignments.value = false }
}

async function punch() {
  if (disabled.value) return
  if (verificationRequired.value) {
    if (!startWeComLogin('/attendance/punch')) message.value = '无法发起授权，请重新从企业微信工作台进入'
    return
  }
  if (refreshRequired.value || !status.value) { await refresh(); return }
  if (selected.value === 'evening') {
    message.value = ''
    await readAssignments()
    if (!active || assignments.value === null) return
    if (assignments.value.length) {
      quantityDialog.value?.showModal()
      return
    }
  }
  if (training) { message.value = '当前员工没有进行中的派工，请先完成员工派工。'; return }
  if (preview) finishPreview()
  else await submitActual()
}

async function confirmQuantity() {
  if (phase.value !== 'ready' || previewNeedsReload.value || !assignments.value || !quantityDialog.value?.open) return
  for (const row of assignments.value) {
    const quantity = quantities.value[row.assignment_id]
    const remaining = Number(row.required_quantity) - Number(row.completed_quantity)
    if (!validQuantity(quantity)) {
      quantityError.value = quantity ? '' : '请填写报工数量。'
    } else if (Number(quantity) > remaining) {
      quantityError.value = row.task_number + ' · ' + row.operation_name + ' 剩余可报 ' + quantityText(String(remaining)) + row.unit
    } else {
      continue
    }
    document.getElementById('punch-' + row.assignment_id)?.focus()
    return
  }
  const lines = assignments.value.map(({ assignment_id }) => ({ assignment_id, quantity: Number(quantities.value[assignment_id]) }))
  if (preview) {
    phase.value = 'submitting'
    quantityError.value = ''
    try {
      await preview.submitReports(lines)
    } catch (error) {
      previewNeedsReload.value = isAxiosError(error) && [409, 412].includes(error.response?.status ?? 0)
      quantityError.value = errorMessage(error, '报工保存失败，请重试。')
      return
    } finally { phase.value = 'ready' }
    quantityDialog.value.close()
    finishPreview()
    return
  }
  quantityDialog.value.close()
  void submitActual(lines)
}

function resetPreview() {
  if (!preview) return
  selected.value = 'evening'
  status.value = {
    date: new Intl.DateTimeFormat('sv-SE', { ...zone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date()),
    employee_name: preview.employeeName, can_repeat: false, rule_name: '', blocked_reason: '', locations: [], records: [], etag: '',
  }
  receipt.value = undefined
  receiptTab.value = undefined
  assignments.value = null
  quantities.value = {}
  phase.value = 'ready'
}

function finishPreview() {
  if (!status.value || !preview) return
  const record = { time: new Date().toISOString(), location: training ? '练习车间' : '本地体验' }
  status.value.records.push({ ...record, kind: current.value.label + '打卡', erp_shift: selected.value, exception: '' })
  receipt.value = record
  receiptTab.value = selected.value
}

async function submitActual(reportLines?: PunchReportLine[]) {
  if (preview || disabled.value || !status.value) return
  message.value = ''
  phase.value = 'locating'
  try {
    const position = await getCurrentPunchLocation()
    if (!active) return
    phase.value = 'submitting'
    receipt.value = await submitPunch(position, status.value.etag, selected.value, reportLines)
    submittedReportCount.value = reportLines?.length ?? 0
    receiptTab.value = selected.value
    if (active) await refresh()
  } catch (error) {
    // 请求送达后若未收到明确结果，先读回当天记录，不能直接再次提交。
    refreshRequired.value = phase.value === 'submitting'
    reportError(error)
  } finally { phase.value = 'ready' }
}

onMounted(() => {
  document.title = '上下班打卡'
  timer = window.setInterval(() => { now.value = new Date() }, 1000)
  if (preview) resetPreview()
  else if (inWeCom) void refresh(true)
  else { phase.value = 'ready'; message.value = '请在手机企业微信中打开此页面' }
})
onUnmounted(() => { active = false; window.clearInterval(timer); document.title = previousTitle })
</script>

<template>
  <main class="punch-page" :data-shift="selected" @touchstart.passive="lastTouchY = $event.touches[0]?.clientY ?? 0"
    @touchmove="containDrag" @gesturestart.prevent @gesturechange.prevent @dblclick.prevent @contextmenu.prevent>
  <svg class="symbols" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <symbol id="sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></symbol>
    <symbol id="moon" viewBox="0 0 24 24"><path d="M20 14.2A8.5 8.5 0 0 1 9.8 4a8.5 8.5 0 1 0 10.2 10.2Z"/></symbol>
    <symbol id="enter" viewBox="0 0 24 24"><path d="M14 4h5v16h-5M3 12h12m-5-5 5 5-5 5"/></symbol>
    <symbol id="exit" viewBox="0 0 24 24"><path d="M10 4H5v16h5m0-8h11m-5-5 5 5-5 5"/></symbol>
    <symbol id="close" viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></symbol>
    <symbol id="person" viewBox="0 0 24 24"><circle cx="12" cy="8" r="3"/><path d="M5 20v-2a7 7 0 0 1 14 0v2"/></symbol>
  </svg>
    <section ref="card" class="punch-card" aria-label="上下班打卡">
      <div class="heading"><h1>上下班打卡</h1><div class="date"><strong>{{ dayLabel.format(date) }}</strong><span>{{ weekday.format(date) }}</span></div></div>
      <div class="tabs" role="tablist" aria-label="打卡时段">
        <button v-for="shift in shifts" :id="'tab-' + shift.key" :key="shift.key" type="button" role="tab"
          :aria-selected="selected === shift.key" aria-controls="shift-panel" :disabled="(training && shift.key === 'morning') || readingAssignments || phase === 'locating' || phase === 'submitting'" @click="selected = shift.key">
          <svg aria-hidden="true"><use :href="'#' + shift.icon" /></svg>{{ shift.label }}
        </button>
      </div>
      <section id="shift-panel" class="ticket" role="tabpanel" :aria-labelledby="'tab-' + selected">
        <div :key="selected" class="scene change">
          <img :src="selected === 'morning' ? morningArt : eveningArt" alt="" width="1092" height="420" draggable="false">
          <div class="scene-clock"><span>{{ current.punched ? current.label + '打卡时间' : '当前时间' }}</span><time>{{ displayTime }}</time></div>
        </div>
        <div class="action-area">
          <div class="status-line">
            <div><h2>{{ selected === 'morning' ? '上班签到' : '下班签退' }}</h2>
              <p v-if="status?.employee_name" class="person"><svg aria-hidden="true"><use href="#person" /></svg>{{ status.employee_name }}
                <button v-if="preview && !training" class="refresh" type="button" @click="emit('exit-preview')">换员工</button></p></div>
            <span class="state" :class="{ done: current.punched }">{{ current.punched ? '已打卡' : current.exception || (status ? '暂无记录' : '未核对') }}</span>
          </div>
          <p v-if="!preview && title" class="site">打卡地点 · {{ title }}<span v-if="detail && detail !== title">　{{ detail }}</span></p>
          <div v-if="displayedRecord" :key="displayedRecord.time" class="receipt play" aria-live="polite">
            <svg class="stamp" viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="14.5" /><path d="m11 18 4.5 4.5L25.5 12" /></svg>
            <div><strong>{{ training ? '报工已提交，等待主管核实' : preview ? (selected === 'evening' && assignments?.length ? '体验报工已提交' : '体验打卡已完成') : currentReceipt ? '打卡记录已提交至企业微信' : current.label + '已打卡' }}</strong>
              <small>{{ fullClock.format(new Date(displayedRecord.time)) }}　{{ displayedRecord.location }}</small>
              <small v-if="!preview && currentReceipt && submittedReportCount">报工已提交，等待主管核实。</small></div>
          </div>
          <button v-if="!done || refreshRequired" class="primary punch-button" type="button" :disabled="disabled" @click="punch">
            <svg aria-hidden="true"><use :href="selected === 'morning' ? '#enter' : '#exit'" /></svg><strong>{{ buttonLabel }}</strong>
          </button>
          <p class="rule-note">{{ training ? '按派工填写完成数量，主管核实后生成报工单。' : preview ? (selected === 'evening' ? '下班报工保存到本地 ERP，由主管核实。' : '上班打卡仅供体验。') : '正式打卡时获取定位，上下班类型由企业微信判定。' }}</p>
          <template v-if="preview && displayedRecord">
            <p v-for="row in selected === 'evening' ? displayAssignments : []" :key="row.assignment_id" class="site">{{ row.task_number }} · {{ row.label }}　{{ quantities[row.assignment_id] }}{{ row.unit }}</p>
            <a v-if="!training && selected === 'evening' && assignments?.length" class="refresh" href="/m/production-report?view=today">查看今日报工记录</a>
            <button v-if="!training" class="refresh" type="button" @click="resetPreview">{{ selected === 'evening' && assignments?.length ? '再填一笔' : '再试一次' }}</button>
          </template>
          <p v-if="message || status?.blocked_reason" class="feedback" role="status">{{ message || status?.blocked_reason }}</p>
          <p v-else-if="selected === 'evening' && assignmentsError" class="feedback" role="alert">{{ assignmentsError }}</p>
          <button v-if="!preview && (receipt || status?.blocked_reason) && inWeCom" class="refresh" :disabled="phase !== 'ready' || readingAssignments" @click="receipt = undefined; refresh()">刷新记录</button>
        </div>
      </section>
      <section class="records" aria-labelledby="records-title">
        <div class="record-head"><h2 id="records-title">今日记录</h2><span>{{ status ? summaries.filter(item => item.punched).length + ' / 2 项' : '未核对' }}</span></div>
        <ul>
          <li v-for="row in summaries" :key="row.key">
            <span class="shift-icon" :class="row.key === 'morning' ? 'am' : 'pm'"><svg aria-hidden="true"><use :href="'#' + row.icon" /></svg></span>
            <div class="row-copy"><strong>{{ row.label }}打卡</strong><small v-if="row.punched?.erp_shift && row.punched.kind && !row.punched.kind.startsWith(row.label)">企微类型 · {{ row.punched.kind }}</small><small v-if="row.exception">{{ row.exception }}</small></div>
            <time :class="{ 'has-time': row.punched }">{{ row.punched ? fullClock.format(new Date(row.punched.time)) : status ? '暂无记录' : '—' }}</time>
          </li>
          <li v-for="(row, index) in otherRecords" :key="index" class="other-record"><div class="row-copy"><strong>{{ row.kind || '打卡记录' }}</strong><small v-if="row.exception">{{ row.exception }}</small></div><time>{{ fullClock.format(new Date(row.time)) }}</time></li>
        </ul>
      </section>
    </section>
    <dialog ref="quantityDialog" aria-labelledby="quantity-title" @cancel="phase === 'submitting' && $event.preventDefault()">
      <form id="quantity-form" novalidate @input="!previewNeedsReload && (quantityError = '')" @submit.prevent="confirmQuantity">
        <div class="dialog-heading"><h2 id="quantity-title">填写报工数量</h2><button type="button" class="close" aria-label="取消" :disabled="phase === 'submitting'" @click="quantityDialog?.close()"><svg aria-hidden="true"><use href="#close" /></svg></button></div>
        <p v-if="readingAssignments" role="status">正在读取派工…</p>
        <div v-else-if="assignmentsError" role="alert">{{ assignmentsError }} <button type="button" class="refresh" @click="readAssignments">重新读取</button></div>
        <p v-else-if="assignments?.length === 0">暂无派工任务</p>
        <div v-for="row in displayAssignments" :key="row.assignment_id" class="assignment">
          <div class="assignment-summary">
            <strong :title="row.task_number">{{ row.task_number }}</strong>
            <span :title="row.product_base_name">{{ row.product_base_name }}</span>
            <label :for="'punch-' + row.assignment_id" :title="row.label">{{ row.label }}</label>
          </div>
          <div class="assignment-details">
            <span>总次数<b>{{ quantityText(row.required_quantity) }}{{ row.unit }}</b></span>
            <span>已完成<b>{{ quantityText(row.completed_quantity) }}{{ row.unit }}</b></span>
            <input :id="'punch-' + row.assignment_id" v-model="quantities[row.assignment_id]" class="quantity-field" type="text" inputmode="numeric" autocomplete="off" required :disabled="phase === 'submitting'"
              placeholder="报工数量" :aria-label="[row.task_number, row.product_base_name, row.label].join(' ') + '报工数量'" :aria-invalid="!!quantities[row.assignment_id] && !validQuantity(quantities[row.assignment_id])">
          </div>
          <p v-if="quantities[row.assignment_id] && !validQuantity(quantities[row.assignment_id])" class="quantity-hint" role="alert">请输入 0 或更大的整数，最多 14 位。</p>
        </div>
        <p v-if="quantityError" class="quantity-hint" role="alert">{{ quantityError }} <button v-if="previewNeedsReload" type="button" class="refresh" @click="readAssignments">重新读取派工</button></p>
        <button class="primary" type="submit" :disabled="phase === 'submitting' || previewNeedsReload || assignments === null">{{ phase === 'submitting' ? '正在提交' : training ? '确认下班报工' : preview ? '确认体验报工' : '确认下班打卡' }}</button>
      </form>
    </dialog>
  </main>
</template>

<style scoped src="./punch.css"></style>
