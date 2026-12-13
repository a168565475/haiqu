<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChatDotRound, Refresh } from '@element-plus/icons-vue'

import { fetchWeeklyReport, fetchWorkbench, outreachErrorMessage } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { WeeklyReportPage, WorkbenchSummary } from '@/types/outreach'
import WeeklyReportDialog from './WeeklyReportDialog.vue'

const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_leadcompany'))
const can = (perm: string) => authStore.hasPermission(perm)

const data = ref<WorkbenchSummary | null>(null)
const weekly = ref<WeeklyReportPage | null>(null)
const weeklyVisible = ref(false)
const loading = ref(false)
const errorMessage = ref('')
let timer: number | undefined

const greeting = computed(() => {
  const hour = new Date().getHours()
  return hour < 11 ? '早上好' : hour < 13 ? '中午好' : hour < 18 ? '下午好' : '晚上好'
})
const today = computed(() => new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }))
const sendPercent = computed(() => {
  const s = data.value?.sending
  return s && s.capacity ? Math.min(100, Math.round((s.sent_today / s.capacity) * 100)) : 0
})
const weekMax = computed(() => Math.max(1, ...(data.value?.sending.week || []).map(day => day.sent)))
const weekTotals = computed(() => (data.value?.sending.week || []).reduce(
  (sum, day) => ({ sent: sum.sent + day.sent, replied: sum.replied + day.replied }), { sent: 0, replied: 0 }))
const busyJobs = computed(() => {
  const jobs = data.value?.jobs
  if (!jobs) return []
  return [
    { label: '核验官网', count: jobs.verifying },
    { label: '生成开发信', count: jobs.generating },
    { label: '搜索客户', count: jobs.searching },
    { label: '业务助手', count: jobs.assistant },
  ].filter(item => item.count > 0)
})
type ListTab = 'replies' | 'review' | 'leads'
const tab = ref<ListTab>('replies')
const tabTouched = ref(false)
const tasks = computed(() => {
  const d = data.value
  if (!d) return []
  return [
    { key: 'replies' as ListTab, step: 1, title: '回复客户', count: d.replies.total, hot: d.replies.interested,
      meta: d.replies.interested ? `${d.replies.interested} 封有兴趣` : d.replies.question ? `${d.replies.question} 封在提问` : '',
      action: '去回复', go: () => go('outreach-inbound', { handled: 'false' }) },
    { key: 'review' as ListTab, step: 2, title: '审核开发信', count: d.review.total, hot: 0,
      meta: d.review.drafting ? `${d.review.drafting} 封生成中` : '', action: '去审核', go: () => go('outreach-sequences') },
    { key: 'leads' as ListTab, step: 3, title: '开发新客户', count: d.leads.total, hot: 0,
      meta: d.leads.total ? `A ${d.leads.a} · B ${d.leads.b}` : '', action: '去开发',
      go: () => go('outreach-companies', { grade: 'A,B', developed: 'false', ordering: 'score' }) },
  ]
})
const doneCount = computed(() => tasks.value.filter(item => !item.count).length)

function pickTab() {
  if (tabTouched.value || !data.value) return
  tab.value = tasks.value.find(item => item.count)?.key || 'replies'
}

function chooseTab(value: ListTab) {
  tab.value = value
  tabTouched.value = true
}

const MAILBOX_STATE: Record<string, { label: string; tone: string }> = {
  OK: { label: '正常', tone: 'good' },
  PAUSED: { label: '已暂停', tone: 'bad' },
  OFF: { label: '未启用', tone: 'muted' },
  RECEIVE_ERROR: { label: '收信异常', tone: 'warn' },
}

async function load(quiet = false) {
  if (!quiet) loading.value = true
  try {
    data.value = await fetchWorkbench()
    errorMessage.value = ''
    pickTab()
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

function ago(value: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60000))
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} 小时前`
  return `${Math.round(hours / 24)} 天前`
}

function weekday(date: string) {
  return ['日', '一', '二', '三', '四', '五', '六'][new Date(`${date}T00:00:00`).getDay()]
}

function searchFromReport(query: Record<string, string>) {
  weeklyVisible.value = false
  go('outreach-search', query)
}

function go(name: string, query: Record<string, string> = {}) {
  void router.push({ name, query })
}

onMounted(() => {
  if (!canView.value) return
  void load()
  if (can('outreach.review_all_sequences')) {
    fetchWeeklyReport().then(result => { weekly.value = result }).catch(() => { weekly.value = null })
  }
  timer = window.setInterval(() => { if (document.visibilityState === 'visible') void load(true) }, 60000)
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <section class="outreach-page workbench-page">
    <el-empty v-if="!canView" description="当前账号无权查看获客工作台" :image-size="72" />
    <template v-else>
      <header class="hello">
        <div class="hello-text">
          <h1>{{ greeting }}，{{ data?.name || '' }}</h1>
          <p>
            <span>{{ today }}</span>
            <span v-if="data" class="scope">{{ data.scope === 'all' ? '全部业务员' : '我的客户' }}</span>
            <span v-if="data" class="progress-text">今天的任务 {{ doneCount }} / 3 已完成</span>
          </p>
        </div>
        <div class="hello-actions">
          <el-button v-if="can('outreach.add_assistantthread')" type="primary" :icon="ChatDotRound" @click="go('outreach-assistant')">问业务助手</el-button>
          <el-button :icon="Refresh" :loading="loading" circle aria-label="刷新" @click="load()" />
        </div>
      </header>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false" />

      <div v-if="!data && loading" class="tasks">
        <el-skeleton v-for="n in 3" :key="n" animated :rows="2" class="glass task" />
      </div>

      <template v-if="data">
        <section class="tasks" aria-label="今天的任务">
          <article v-for="item in tasks" :key="item.key" :class="['glass', 'task', `task--${item.key}`, { done: !item.count, hot: item.hot }]">
            <div class="task-head">
              <span class="step">{{ item.count ? item.step : '✓' }}</span>
              <span class="task-title">{{ item.title }}</span>
            </div>
            <div class="task-body">
              <strong class="task-number">{{ item.count }}</strong>
              <span class="task-unit">{{ item.key === 'leads' ? '家' : '封' }}</span>
              <span v-if="item.meta" :class="['task-meta', { 'task-meta--hot': item.hot }]">{{ item.meta }}</span>
            </div>
            <el-button v-if="item.count" class="task-go" :type="item.step === 1 || item.hot ? 'primary' : 'default'" @click="item.go()">
              {{ item.action }} →
            </el-button>
            <span v-else class="task-done">已完成</span>
          </article>
        </section>

        <div class="columns">
          <section class="glass panel list-panel">
            <header class="list-head">
              <div class="seg" role="tablist">
                <button v-for="item in tasks" :key="item.key" role="tab" :aria-selected="tab === item.key"
                  :class="{ on: tab === item.key }" @click="chooseTab(item.key)">
                  {{ item.key === 'replies' ? '客户回信' : item.key === 'review' ? '待审核' : '好客户' }}
                  <em v-if="item.count">{{ item.count }}</em>
                </button>
              </div>
              <el-button link type="primary" @click="tasks.find(item => item.key === tab)?.go()">全部 →</el-button>
            </header>

            <ul v-if="tab === 'replies' && data.replies.items.length" class="rows">
              <li v-for="item in data.replies.items" :key="item.id" class="row">
                <span class="avatar" :class="`avatar--${item.ai_label || 'none'}`">{{ (item.company_name || item.from_name || item.from_address).slice(0, 1).toUpperCase() }}</span>
                <div class="row-body">
                  <div class="row-title">
                    <strong>{{ item.company_name || item.from_name || item.from_address }}</strong>
                    <span v-if="item.ai_label_text" class="pill" :class="{ 'pill--hot': item.ai_label === 'INTERESTED', 'pill--warm': item.ai_label === 'QUESTION' }">{{ item.ai_label_text }}</span>
                  </div>
                  <p class="row-text">{{ item.summary || item.subject }}</p>
                </div>
                <span class="row-time">{{ ago(item.received_at) }}</span>
                <el-button v-if="can('outreach.add_assistantthread')" size="small" type="primary" plain
                           @click="go('outreach-assistant', { inbound: item.id })">回复建议</el-button>
              </li>
            </ul>

            <ul v-else-if="tab === 'review' && data.review.items.length" class="rows">
              <li v-for="item in data.review.items" :key="item.id" class="row row--click" @click="router.push({ name: 'outreach-sequence-review', params: { id: item.id } })">
                <span class="avatar avatar--lang">{{ (item.language || 'en').toUpperCase() }}</span>
                <div class="row-body">
                  <div class="row-title"><strong>{{ item.company_name }}</strong></div>
                  <p class="row-text">{{ [item.contact_name, item.to_email].filter(Boolean).join(' · ') }}</p>
                </div>
                <span class="row-time">{{ ago(item.created_at) }}</span>
                <el-button size="small" type="primary">审核</el-button>
              </li>
            </ul>

            <ul v-else-if="tab === 'leads' && data.leads.items.length" class="rows">
              <li v-for="item in data.leads.items" :key="item.id" class="row">
                <span class="avatar" :class="`avatar--grade-${item.grade}`">{{ item.grade }}</span>
                <div class="row-body">
                  <div class="row-title">
                    <strong>{{ item.name }}</strong>
                    <span class="row-sub">{{ [item.country_code, item.website_domain].filter(Boolean).join(' · ') }}</span>
                  </div>
                  <p class="row-text">{{ item.grade_reason.replace(/\s*\[E\d+\]/g, '') }}</p>
                </div>
                <span v-if="item.score !== null" class="score" :title="`有证据的维度满分 ${item.score_max}`">
                  <strong>{{ item.score }}</strong><small>/{{ item.score_max }}</small>
                </span>
                <div class="row-actions">
                  <el-button size="small" @click="go('outreach-companies', { open: item.id })">打开</el-button>
                  <el-button v-if="can('outreach.add_assistantthread')" size="small" type="primary" plain
                             @click="go('outreach-assistant', { scenario: 'research', company: item.id })">AI 背调</el-button>
                </div>
              </li>
            </ul>

            <div v-else class="empty">
              <span class="empty-mark">✓</span>
              <span>{{ tab === 'replies' ? '没有待处理的回信' : tab === 'review' ? '没有待审核的开发信' : '没有待开发的 A/B 客户' }}</span>
              <el-button v-if="tab === 'leads' && can('outreach.view_searchsettings')" size="small" type="primary" plain @click="go('outreach-search')">去找客户</el-button>
            </div>
          </section>

          <aside class="col-side">
            <section class="glass panel">
              <header class="panel-head">
                <h2>今日发信</h2>
                <el-button link type="primary" @click="go('outreach-outbound')">明细</el-button>
              </header>
              <div class="send-summary">
                <el-progress type="circle" :percentage="sendPercent" :width="76" :stroke-width="7" class="ring">
                  <template #default><span class="ring-text">{{ sendPercent }}%</span></template>
                </el-progress>
                <dl>
                  <div><dt>已发</dt><dd>{{ data.sending.sent_today }}<small> / {{ data.sending.capacity }}</small></dd></div>
                  <div><dt>待发</dt><dd>{{ data.sending.queued_today }}</dd></div>
                  <div><dt>失败</dt><dd :class="{ bad: data.sending.failed_today }">{{ data.sending.failed_today }}</dd></div>
                  <div><dt>跟进中</dt><dd>{{ data.sending.active_sequences }}<small> 位</small></dd></div>
                </dl>
              </div>
              <div class="week-head"><span>近 7 天</span><span>发 {{ weekTotals.sent }} · 回 {{ weekTotals.replied }}</span></div>
              <div class="week" role="table" aria-label="近 7 天每天发信和回信数量">
                <div v-for="day in data.sending.week" :key="day.date" class="week-day" role="row">
                  <el-tooltip :content="`${day.date.slice(5)}：发 ${day.sent} 封，回 ${day.replied} 封`" placement="top">
                    <div class="bar-track" role="cell">
                      <span class="bar-value">{{ day.sent || '' }}</span>
                      <div class="bar" :style="{ height: `${Math.max(day.sent ? 4 : 0, (day.sent / weekMax) * 64)}px` }" />
                    </div>
                  </el-tooltip>
                  <span class="week-label" role="cell">{{ weekday(day.date) }}</span>
                  <span class="week-reply" :class="{ on: day.replied }" role="cell">{{ day.replied || '' }}</span>
                </div>
              </div>
            </section>

            <section class="glass panel">
              <header class="panel-head">
                <h2>发信邮箱</h2>
                <el-button v-if="can('mailer.view_sendsettings')" link type="primary" @click="go('outreach-send-settings')">设置</el-button>
              </header>
              <ul v-if="data.mailboxes.length" class="boxes">
                <li v-for="box in data.mailboxes" :key="box.id" class="box">
                  <div class="box-top">
                    <span class="state-dot" :class="`state-dot--${MAILBOX_STATE[box.state].tone}`" />
                    <span class="box-email">{{ box.email }}</span>
                    <span class="box-count">{{ box.sent_today }}/{{ box.daily_limit }}</span>
                  </div>
                  <div v-if="box.state !== 'OK' || box.note" class="box-note">{{ MAILBOX_STATE[box.state].label }}<template v-if="box.note">：{{ box.note }}</template></div>
                </li>
              </ul>
              <div v-else class="empty empty--small">没有邮箱</div>
            </section>

            <section v-if="weekly?.report || weekly?.can_generate" class="glass panel">
              <header class="panel-head">
                <h2>每周简报</h2>
                <el-button link type="primary" @click="weeklyVisible = true">{{ weekly.report ? '看简报' : '生成' }}</el-button>
              </header>
              <template v-if="weekly.report">
                <div class="week-head"><span>{{ weekly.report.stats.week_start.slice(5).replace('-', '/') }} – {{ weekly.report.stats.week_end.slice(5).replace('-', '/') }}</span>
                  <span>发 {{ weekly.report.stats.totals.sent }} · 回 {{ weekly.report.stats.totals.replies }} · 有兴趣 {{ weekly.report.stats.totals.hot }}</span></div>
                <p class="weekly-text">{{ weekly.report.summary_zh }}</p>
              </template>
              <div v-else class="empty empty--small">还没有简报</div>
            </section>

            <section v-if="busyJobs.length" class="glass panel">
              <header class="panel-head"><h2>后台进行中</h2></header>
              <ul class="jobs">
                <li v-for="job in busyJobs" :key="job.label"><i class="spin" />{{ job.label }}<strong>{{ job.count }}</strong></li>
              </ul>
            </section>

            <section v-if="can('outreach.view_assistantthread') && data.assistant.length" class="glass panel">
              <header class="panel-head">
                <h2>最近问过助手</h2>
                <el-button link type="primary" @click="go('outreach-assistant')">全部</el-button>
              </header>
              <ul class="threads">
                <li v-for="item in data.assistant" :key="item.id" @click="go('outreach-assistant', { thread: item.id })">
                  <span>{{ item.title }}</span><em>{{ ago(item.updated_at) }}</em>
                </li>
              </ul>
            </section>
          </aside>
        </div>
      </template>
      <WeeklyReportDialog v-if="weekly" v-model="weeklyVisible" @search="searchFromReport" />
    </template>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/workbench' as workbench;

.workbench-page { display: flex; flex-direction: column; gap: 16px; min-height: 0; overflow: auto; padding: 4px 2px 16px; }
.glass { @include workbench.glass-card; transform: none !important; }

.hello {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
  h1 { margin: 0; font-size: 24px; font-weight: 700; letter-spacing: -0.01em; }
  p { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 6px 0 0; color: var(--erp-color-text-secondary); font-size: 13px; }
}
.hello-actions { display: flex; align-items: center; gap: 8px; }
.scope { padding: 1px 9px; border-radius: 999px; background: color-mix(in srgb, var(--erp-color-brand) 12%, transparent); color: var(--erp-color-brand); font-size: 12px; }
.progress-text { font-variant-numeric: tabular-nums; }

/* 今天的任务 */
.tasks { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.task {
  --accent: var(--erp-color-brand);
  position: relative; display: flex; flex-direction: column; gap: 10px; min-height: 150px; padding: 16px 18px; overflow: hidden;
  &::after { content: ''; position: absolute; inset: auto 0 0 0; height: 3px; background: var(--accent); opacity: .85; }
}
.task--replies { --accent: #2f80ed; }
.task--replies.hot { --accent: #e8590c; background: linear-gradient(135deg, color-mix(in srgb, #e8590c 9%, transparent), transparent 65%), var(--erp-glass-background); }
.task--review { --accent: #7048e8; }
.task--leads { --accent: #2b8a3e; }
.task.done { --accent: var(--erp-color-border); }
.task-head { display: flex; align-items: center; gap: 10px; }
.step {
  display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%;
  background: var(--accent); color: #fff; font-size: 13px; font-weight: 700;
}
.task.done .step { background: color-mix(in srgb, #2b8a3e 16%, transparent); color: #2b8a3e; }
.task-title { font-size: 15px; font-weight: 600; color: var(--erp-color-text-primary); }
.task-body { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 6px; }
.task-number { font-size: 40px; font-weight: 700; line-height: 1; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; color: var(--erp-color-text-primary); }
.task.done .task-number { color: var(--erp-color-text-muted); }
.task-unit { color: var(--erp-color-text-secondary); font-size: 13px; }
.task-meta { margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 12px; }
.task-meta--hot { background: color-mix(in srgb, #e8590c 15%, transparent); color: #c2410c; font-weight: 600; }
.task-go { align-self: flex-start; margin-top: auto; }
.task-done { margin-top: auto; color: #2b8a3e; font-size: 13px; }

/* 列表 */
.columns { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 14px; align-items: start; }
.col-side { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.panel { padding: 14px 16px; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; h2 { margin: 0; font-size: 15px; } }
.list-panel { min-height: 320px; }
.list-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.seg {
  display: inline-flex; gap: 2px; padding: 3px; border-radius: 10px; background: var(--erp-color-subtle);
  button {
    display: inline-flex; align-items: center; gap: 6px; padding: 6px 14px; border: 0; border-radius: 8px;
    background: transparent; color: var(--erp-color-text-secondary); font: inherit; font-size: 13px; cursor: pointer;
    em { min-width: 18px; padding: 0 6px; border-radius: 999px; background: var(--erp-color-border-subtle); font-size: 11px; font-style: normal; line-height: 18px; text-align: center; }
    &.on { background: var(--erp-glass-background, #fff); color: var(--erp-color-text-primary); font-weight: 600; box-shadow: 0 1px 3px rgb(0 0 0 / 10%);
           em { background: var(--erp-color-brand); color: #fff; } }
  }
}

.rows { margin: 0; padding: 0; list-style: none; }
.row {
  display: flex; align-items: center; gap: 12px; padding: 12px 8px; border-top: 1px solid var(--erp-color-border-subtle);
  &:first-child { border-top: 0; }
}
.row--click { cursor: pointer; border-radius: 8px; &:hover { background: var(--erp-color-hover); } }
.avatar {
  display: grid; flex: none; place-items: center; width: 34px; height: 34px; border-radius: 10px;
  background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 14px; font-weight: 700;
}
.avatar--INTERESTED { background: color-mix(in srgb, #e8590c 16%, transparent); color: #c2410c; }
.avatar--QUESTION { background: color-mix(in srgb, #f08c00 15%, transparent); color: #b45309; }
.avatar--lang { font-size: 11px; }
.avatar--grade-A { background: #2b8a3e; color: #fff; }
.avatar--grade-B { background: #1971c2; color: #fff; }
.row-body { flex: 1; min-width: 0; }
.row-title { display: flex; align-items: center; gap: 8px; min-width: 0; strong { overflow: hidden; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; } }
.row-sub { flex: none; color: var(--erp-color-text-muted); font-size: 12px; }
.row-time { flex: none; color: var(--erp-color-text-muted); font-size: 12px; }
.row-text { margin: 3px 0 0; overflow: hidden; color: var(--erp-color-text-secondary); font-size: 12px; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.row-actions { display: flex; flex: none; gap: 6px; }
.score { flex: none; min-width: 52px; text-align: right; font-variant-numeric: tabular-nums;
  strong { font-size: 18px; color: var(--erp-color-text-primary); } small { color: var(--erp-color-text-muted); font-size: 11px; } }
.pill { flex: none; padding: 1px 8px; border-radius: 999px; background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 11px; line-height: 18px; white-space: nowrap; }
.pill--hot { background: color-mix(in srgb, #e8590c 15%, transparent); color: #c2410c; font-weight: 600; }
.pill--warm { background: color-mix(in srgb, #f08c00 14%, transparent); color: #b45309; }
.empty { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 56px 0 40px; color: var(--erp-color-text-muted); font-size: 13px; }
.empty--small { padding: 12px 0; }
.empty-mark { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; background: color-mix(in srgb, #2b8a3e 14%, transparent); color: #2b8a3e; font-size: 18px; }

/* 今日发信 */
.send-summary { display: flex; align-items: center; gap: 16px; }
.ring :deep(.el-progress-circle__path) { stroke: #0c8599 !important; }
.ring-text { font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--erp-color-text-primary); }
.send-summary dl { display: grid; flex: 1; grid-template-columns: 1fr 1fr; gap: 8px 12px; margin: 0;
  dt { color: var(--erp-color-text-muted); font-size: 11px; }
  dd { margin: 1px 0 0; font-size: 17px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--erp-color-text-primary);
       small { font-size: 11px; font-weight: 400; color: var(--erp-color-text-muted); } &.bad { color: var(--el-color-danger); } } }
.week-head { display: flex; justify-content: space-between; margin: 16px 0 6px; padding-top: 12px; border-top: 1px solid var(--erp-color-border-subtle);
  color: var(--erp-color-text-muted); font-size: 12px; }
.week { display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; align-items: end; }
.week-day { display: flex; flex-direction: column; align-items: center; gap: 3px; }
.bar-track { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 2px; width: 100%; height: 82px; cursor: default; }
.bar { width: 100%; max-width: 20px; border-radius: 4px 4px 0 0; background: #0c8599; transition: height 300ms ease; }
.bar-value { min-height: 14px; color: var(--erp-color-text-secondary); font-size: 11px; line-height: 14px; }
.week-label { color: var(--erp-color-text-muted); font-size: 11px; }
.week-reply { min-width: 18px; min-height: 16px; border-radius: 999px; font-size: 11px; line-height: 16px; text-align: center; }
.week-reply.on { background: color-mix(in srgb, #e8590c 14%, transparent); color: #c2410c; font-weight: 600; }

/* 邮箱 */
.boxes { display: flex; flex-direction: column; gap: 10px; margin: 0; padding: 0; list-style: none; }
.box-top { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.box-email { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.box-count { flex: none; color: var(--erp-color-text-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
.box-note { margin: 3px 0 0 16px; color: var(--el-color-danger); font-size: 12px; }
.state-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; }
.state-dot--good { background: #2b8a3e; }
.state-dot--bad { background: var(--el-color-danger); }
.state-dot--warn { background: #f08c00; }
.state-dot--muted { background: #adb5bd; }

.jobs { margin: 0; padding: 0; list-style: none; li { display: flex; align-items: center; gap: 8px; padding: 5px 0; font-size: 13px; strong { margin-left: auto; } } }
.spin { width: 12px; height: 12px; border: 2px solid var(--erp-color-border); border-top-color: var(--erp-color-brand); border-radius: 50%; animation: spin 0.9s linear infinite; }
.threads {
  margin: 0; padding: 0; list-style: none;
  li { display: flex; gap: 8px; padding: 7px 6px; border-radius: 8px; font-size: 13px; cursor: pointer;
       span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
       em { flex: none; color: var(--erp-color-text-muted); font-size: 11px; font-style: normal; }
       &:hover { background: var(--erp-color-hover); } }
}

@keyframes spin { to { transform: rotate(360deg); } }

@media (max-width: 1200px) { .columns { grid-template-columns: 1fr; } }
@media (max-width: 900px) { .tasks { grid-template-columns: 1fr; } .task { min-height: 0; } }
@media (max-width: 640px) { .row { flex-wrap: wrap; } .row-actions { width: 100%; justify-content: flex-end; } }
@media (prefers-reduced-motion: reduce) { .bar { transition: none; } .spin { animation: none; } }
.weekly-text { margin: 6px 0 0; font-size: 13px; line-height: 20px; color: var(--el-text-color-primary); display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
</style>
