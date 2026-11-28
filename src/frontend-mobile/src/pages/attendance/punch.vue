<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { isAxiosError } from 'axios'
import { getPunchStatus, submitPunch, type PunchReceipt, type PunchStatus } from '@/api/attendancePunch'
import { errorMessage } from '@/utils/errors'
import { isWeComBrowser, startWeComLogin } from '@/utils/wecom'
import { getCurrentPunchLocation } from '@/utils/wecomLocation'

const inWeCom = isWeComBrowser()
const card = ref<HTMLElement>()
let lastTouchY = 0
const status = ref<PunchStatus>()
const receipt = ref<PunchReceipt>()
const phase = ref<'loading' | 'ready' | 'locating' | 'submitting'>('loading')
const message = ref('')
const refreshRequired = ref(false)
const verificationRequired = ref(false)
const now = ref(new Date())
const clock = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const previousTitle = document.title
const verificationKey = 'mobile:attendance:wecom-verification'
let timer: number | undefined
let active = true

const locations = computed(() => status.value?.locations || [])
const site = computed(() => receipt.value
  ? locations.value.find(place => place.name === receipt.value!.location)
  : locations.value.length === 1 ? locations.value[0] : undefined)
const title = computed(() => receipt.value?.location || site.value?.name
  || (locations.value.length > 1 ? '可打卡地点' : '上下班打卡'))
const detail = computed(() => site.value?.detail || (locations.value.length > 1 ? locations.value.map(place => place.name).join('、') : ''))
const latest = computed(() => status.value?.records.filter(record => !record.exception.includes('未打卡')).at(-1))
const disabled = computed(() => !inWeCom || phase.value !== 'ready' || !!receipt.value || !!status.value?.blocked_reason)
const buttonLabel = computed(() => {
  if (phase.value === 'loading') return '读取中'
  if (phase.value === 'locating') return '正在定位'
  if (phase.value === 'submitting') return '正在提交'
  if (receipt.value) return '已提交'
  if (verificationRequired.value) return '重新验证'
  if (refreshRequired.value) return '重新核对'
  return '上下班打卡'
})

function containDrag(event: TouchEvent) {
  const point = event.touches[0]
  const panel = card.value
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

async function refresh() {
  phase.value = 'loading'
  message.value = ''
  refreshRequired.value = false
  verificationRequired.value = false
  try {
    status.value = await getPunchStatus()
    try { window.sessionStorage.removeItem(verificationKey) } catch { return }
  } catch (error) {
    status.value = undefined
    refreshRequired.value = true
    reportError(error)
  } finally { phase.value = 'ready' }
}

async function punch() {
  if (disabled.value) return
  if (verificationRequired.value) {
    if (!startWeComLogin('/attendance/punch')) message.value = '无法发起授权，请重新从企业微信工作台进入'
    return
  }
  if (refreshRequired.value || !status.value) { await refresh(); return }
  message.value = ''
  phase.value = 'locating'
  try {
    const position = await getCurrentPunchLocation()
    if (!active) return
    phase.value = 'submitting'
    receipt.value = await submitPunch(position, status.value.etag)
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
  if (inWeCom) void refresh()
  else { phase.value = 'ready'; message.value = '请在手机企业微信中打开此页面' }
})
onUnmounted(() => { active = false; window.clearInterval(timer); document.title = previousTitle })
</script>

<template>
  <main class="punch-page" @touchstart.passive="lastTouchY = $event.touches[0]?.clientY ?? 0"
    @touchmove="containDrag" @gesturestart.prevent @gesturechange.prevent @dblclick.prevent @contextmenu.prevent>
    <section ref="card" class="punch-card" aria-label="上下班打卡">
      <header class="location-header">
        <div class="map-wash" aria-hidden="true"></div>
        <div class="map-pin" aria-hidden="true"><span>{{ status?.employee_name?.slice(-1) || '⌖' }}</span></div>
        <h1>{{ title }}</h1>
        <p v-if="detail" class="site-detail">{{ detail }}</p>
        <p v-if="site && !receipt" class="site-label">打卡地点</p>
      </header>
      <div class="punch-controls">
        <div class="feedback" aria-live="polite">
          <p v-if="receipt" class="success">打卡记录已提交至企业微信</p>
          <p v-if="message || status?.blocked_reason" class="notice">{{ message || status?.blocked_reason }}</p>
          <p v-else-if="latest && !receipt" class="last-record">最近打卡　{{ clock.format(new Date(latest.time)) }} {{ latest.kind }} {{ latest.exception }}</p>
        </div>
        <button type="button" class="punch-button" :class="{ confirmed: receipt }" :disabled="disabled" @click="punch">
          <strong>{{ buttonLabel }}</strong>
          <time>{{ clock.format(receipt ? new Date(receipt.time) : now) }}</time>
        </button>
        <button v-if="(receipt || status?.blocked_reason) && inWeCom" class="refresh" :disabled="phase !== 'ready'" @click="receipt = undefined; refresh()">刷新记录</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.punch-page { position: fixed; inset: 0; display: flex; flex-direction: column; width: 100%; max-width: 640px; height: 100%; height: 100dvh; margin: 0 auto; padding: max(10px, env(safe-area-inset-top)) clamp(10px, 2.8vw, 16px) max(16px, env(safe-area-inset-bottom)); overflow: hidden; overscroll-behavior: none; touch-action: pan-y; -webkit-touch-callout: none; -webkit-user-select: none; user-select: none; color: #17191b; background: #edeff4; }
.punch-card { isolation: isolate; position: relative; flex: 1; display: flex; flex-direction: column; overflow: hidden auto; overscroll-behavior: none; touch-action: pan-y; min-height: 0; border-radius: 12px; text-align: center; background: #fff; box-shadow: 0 4px 14px #38435106; }
.punch-card > * { flex-shrink: 0; }
.location-header { position: relative; isolation: isolate; padding: 36px 14px 14px; }
.map-wash { position: absolute; z-index: -1; inset: 0 0 auto; height: 104px; pointer-events: none; background: linear-gradient(0deg, #fff 0%, #ffffffa1 30%, transparent 95%), linear-gradient(130deg, transparent 21%, #e3e7dd 21.3%, #fff 21.6% 23%, #e3e7dd 23.4%, transparent 23.7%), linear-gradient(73deg, transparent 55%, #e1e8e7 55.5%, #fff 56% 58%, #e1e8e7 58.3%, transparent 58.8%), repeating-linear-gradient(151deg, transparent 0 24px, #ffffffd1 25px 28px, transparent 30px 54px), repeating-linear-gradient(80deg, #f0f2e9 0 42px, #fff 43px 47px, #ebf0f2 48px 82px); }
.map-pin { position: relative; display: grid; place-items: center; width: 44px; height: 44px; margin: 0 auto 19px; background: #fff; border: 1px solid #e0e4df; border-radius: 50%; filter: drop-shadow(0 3px 4px #344a3b16); }
.map-pin::before { content: ''; position: absolute; bottom: -5px; width: 10px; height: 10px; background: #fff; transform: rotate(45deg); border: solid #e0e4df; border-width: 0 1px 1px 0; }
.map-pin span { position: relative; display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; background: #e4f2e9; color: #2d7151; font-weight: 600; font-size: 18px; }
.location-header h1 { margin: 0; color: #27874b; font-size: 21px; line-height: 1.45; font-weight: 600; overflow-wrap: anywhere; }
.site-detail { margin: 4px 0 0; color: #328754; font-size: 14px; line-height: 1.55; overflow-wrap: anywhere; }
.site-label { margin: 4px 0 0; font-size: 12px; color: #626b68; }
.punch-controls { position: relative; margin-top: auto; padding: 24px 15px clamp(32px, 4.3vh, 46px); }
.feedback { max-width: 360px; margin: 0 auto; }
.feedback p { margin: 0 0 15px; font-size: 14px; line-height: 1.55; overflow-wrap: anywhere; }
.notice { color: #994522; } .success { color: #237143; } .last-record { color: #65716b; }
.punch-button { display: inline-flex; flex-direction: column; justify-content: center; align-items: center; width: clamp(148px, 45vw, 198px); aspect-ratio: 1; border: clamp(7px, 2.1vw, 10px) solid #f6c530; border-radius: 50%; color: #17191b; background: #fff; cursor: pointer; }
.punch-button:active:not(:disabled) { background: #fffae9; }
.punch-button strong, .punch-button time { font-size: clamp(18px, 5.1vw, 23px); font-weight: 600; line-height: 1.35; }
.punch-button time { font-variant-numeric: tabular-nums; font-weight: 550; }
.punch-button:disabled { border-color: #dadbd6; color: #61655f; cursor: default; }
.punch-button.confirmed { border-color: #73bf8e; color: #286b40; }
.refresh { display: block; min-height: 44px; margin: 4px auto -12px; padding: 0 12px; border: 0; background: transparent; color: #377558; cursor: pointer; }
</style>
