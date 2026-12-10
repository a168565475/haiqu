<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChatDotRound, Refresh } from '@element-plus/icons-vue'

import { fetchWorkbench, outreachErrorMessage } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { WorkbenchSummary } from '@/types/outreach'

const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_leadcompany'))
const can = (perm: string) => authStore.hasPermission(perm)

const data = ref<WorkbenchSummary | null>(null)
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

function go(name: string, query: Record<string, string> = {}) {
  void router.push({ name, query })
}

onMounted(() => {
  if (!canView.value) return
  void load()
  timer = window.setInterval(() => { if (document.visibilityState === 'visible') void load(true) }, 60000)
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <section class="outreach-page workbench-page">
    <el-empty v-if="!canView" description="当前账号无权查看获客工作台" :image-size="72" />
    <template v-else>
      <header class="hello">
        <div>
          <h1>{{ greeting }}，{{ data?.name || '' }}</h1>
          <p>{{ today }}<el-tag v-if="data" size="small" effect="plain" round class="scope">{{ data.scope === 'all' ? '全部业务员' : '我的客户' }}</el-tag></p>
        </div>
        <el-button :icon="Refresh" :loading="loading" circle @click="load()" />
      </header>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false" />

      <div v-if="!data && loading" class="skeleton-grid">
        <el-skeleton v-for="n in 4" :key="n" animated :rows="2" class="glass tile" />
      </div>

      <template v-if="data">
        <!-- 今天先做 -->
        <section class="tiles">
          <button class="glass tile tile--reply" :class="{ hot: data.replies.hot }" @click="go('outreach-inbound', { handled: 'false' })">
            <span class="tile-label">待处理回信</span>
            <strong class="tile-number">{{ data.replies.total }}</strong>
            <span class="tile-foot">
              <span v-if="data.replies.interested" class="pill pill--hot">有兴趣 {{ data.replies.interested }}</span>
              <span v-if="data.replies.question" class="pill pill--warm">提问 {{ data.replies.question }}</span>
              <span v-if="!data.replies.total" class="pill pill--done">已清空</span>
            </span>
          </button>

          <button class="glass tile tile--review" @click="go('outreach-sequences')">
            <span class="tile-label">待审核开发信</span>
            <strong class="tile-number">{{ data.review.total }}</strong>
            <span class="tile-foot">
              <span v-if="data.review.drafting" class="pill">生成中 {{ data.review.drafting }}</span>
              <span v-if="!data.review.total" class="pill pill--done">已清空</span>
            </span>
          </button>

          <button class="glass tile tile--leads" @click="go('outreach-companies', { grade: 'A,B', developed: 'false', ordering: 'score' })">
            <span class="tile-label">A/B 客户未开发</span>
            <strong class="tile-number">{{ data.leads.total }}</strong>
            <span class="tile-foot">
              <span class="pill pill--a">A {{ data.leads.a }}</span>
              <span class="pill pill--b">B {{ data.leads.b }}</span>
              <span v-if="data.leads.ungraded" class="pill">待分级 {{ data.leads.ungraded }}</span>
            </span>
          </button>

          <button class="glass tile tile--send" @click="go('outreach-outbound')">
            <span class="tile-label">今日发信</span>
            <span class="send-row">
              <strong class="tile-number">{{ data.sending.sent_today }}<small>/{{ data.sending.capacity }}</small></strong>
              <el-progress type="circle" :percentage="sendPercent" :width="54" :stroke-width="6" :show-text="false" class="ring" />
            </span>
            <span class="tile-foot">
              <span v-if="data.sending.queued_today" class="pill">待发 {{ data.sending.queued_today }}</span>
              <span v-if="data.sending.failed_today" class="pill pill--bad">失败 {{ data.sending.failed_today }}</span>
              <span class="pill">进行中 {{ data.sending.active_sequences }} 位客户</span>
            </span>
          </button>
        </section>

        <div class="columns">
          <div class="col-main">
            <!-- 客户回信 -->
            <section class="glass panel">
              <header class="panel-head">
                <h2>客户回信</h2>
                <el-button link type="primary" @click="go('outreach-inbound', { handled: 'false' })">全部</el-button>
              </header>
              <ul v-if="data.replies.items.length" class="rows">
                <li v-for="item in data.replies.items" :key="item.id" class="row">
                  <span class="label-dot" :class="`label-dot--${item.ai_label || 'none'}`" />
                  <div class="row-body">
                    <div class="row-title">
                      <strong>{{ item.company_name || item.from_name || item.from_address }}</strong>
                      <span v-if="item.ai_label_text" class="pill" :class="{ 'pill--hot': item.ai_label === 'INTERESTED', 'pill--warm': item.ai_label === 'QUESTION' }">{{ item.ai_label_text }}</span>
                      <span class="row-time">{{ ago(item.received_at) }}</span>
                    </div>
                    <p class="row-text">{{ item.summary || item.subject }}</p>
                  </div>
                  <el-button v-if="can('outreach.add_assistantthread')" size="small" type="primary" plain
                             @click="go('outreach-assistant', { inbound: item.id })">回复建议</el-button>
                </li>
              </ul>
              <div v-else class="empty">没有待处理的回信</div>
            </section>

            <!-- 好客户 -->
            <section class="glass panel">
              <header class="panel-head">
                <h2>待开发的 A/B 客户</h2>
                <el-button link type="primary" @click="go('outreach-companies', { grade: 'A,B', developed: 'false', ordering: 'score' })">全部</el-button>
              </header>
              <ul v-if="data.leads.items.length" class="rows">
                <li v-for="item in data.leads.items" :key="item.id" class="row">
                  <span class="grade" :class="`grade--${item.grade}`">{{ item.grade }}</span>
                  <div class="row-body">
                    <div class="row-title">
                      <strong>{{ item.name }}</strong>
                      <span v-if="item.score !== null" class="pill pill--score">{{ item.score }}/{{ item.score_max }} 分</span>
                      <span class="row-time">{{ [item.country_code, item.website_domain].filter(Boolean).join(' · ') }}</span>
                    </div>
                    <p class="row-text">{{ item.grade_reason.replace(/\s*\[E\d+\]/g, '') }}</p>
                  </div>
                  <div class="row-actions">
                    <el-button size="small" @click="go('outreach-companies', { open: item.id })">打开</el-button>
                    <el-button v-if="can('outreach.add_assistantthread')" size="small" type="primary" plain
                               @click="go('outreach-assistant', { scenario: 'research', company: item.id })">AI 背调</el-button>
                  </div>
                </li>
              </ul>
              <div v-else class="empty">
                <el-button v-if="can('outreach.view_searchsettings')" type="primary" plain @click="go('outreach-search')">去找客户</el-button>
              </div>
            </section>

            <!-- 待审核 -->
            <section v-if="data.review.items.length" class="glass panel">
              <header class="panel-head">
                <h2>待审核开发信</h2>
                <el-button link type="primary" @click="go('outreach-sequences')">全部</el-button>
              </header>
              <ul class="rows">
                <li v-for="item in data.review.items" :key="item.id" class="row row--click" @click="router.push({ name: 'outreach-sequence-review', params: { id: item.id } })">
                  <span class="lang">{{ (item.language || 'en').toUpperCase() }}</span>
                  <div class="row-body">
                    <div class="row-title">
                      <strong>{{ item.company_name }}</strong>
                      <span class="row-time">{{ ago(item.created_at) }}</span>
                    </div>
                    <p class="row-text">{{ [item.contact_name, item.to_email].filter(Boolean).join(' · ') }}</p>
                  </div>
                  <el-button size="small" type="primary">审核</el-button>
                </li>
              </ul>
            </section>
          </div>

          <aside class="col-side">
            <!-- 近 7 天 -->
            <section class="glass panel">
              <header class="panel-head">
                <h2>近 7 天发信</h2>
                <span class="panel-meta">发 {{ weekTotals.sent }} · 回 {{ weekTotals.replied }}</span>
              </header>
              <div class="week" role="table" aria-label="近 7 天每天发信和回信数量">
                <div v-for="day in data.sending.week" :key="day.date" class="week-day" role="row">
                  <el-tooltip :content="`${day.date.slice(5)}：发 ${day.sent} 封，回 ${day.replied} 封`" placement="top">
                    <div class="bar-track" role="cell">
                      <span class="bar-value">{{ day.sent || '' }}</span>
                      <div class="bar" :style="{ height: `${Math.max(day.sent ? 4 : 0, (day.sent / weekMax) * 92)}px` }" />
                    </div>
                  </el-tooltip>
                  <span class="week-label" role="cell">{{ weekday(day.date) }}</span>
                  <span class="week-reply" :class="{ on: day.replied }" role="cell">{{ day.replied }}</span>
                </div>
                <div class="week-legend"><span /><span>周</span><span>回信</span></div>
              </div>
            </section>

            <!-- 邮箱 -->
            <section class="glass panel">
              <header class="panel-head">
                <h2>发信邮箱</h2>
                <el-button v-if="can('mailer.view_sendsettings')" link type="primary" @click="go('outreach-send-settings')">设置</el-button>
              </header>
              <ul v-if="data.mailboxes.length" class="boxes">
                <li v-for="box in data.mailboxes" :key="box.id" class="box">
                  <div class="box-top">
                    <span class="state" :class="`state--${MAILBOX_STATE[box.state].tone}`">{{ MAILBOX_STATE[box.state].label }}</span>
                    <span class="box-email">{{ box.email }}</span>
                  </div>
                  <el-progress :percentage="box.daily_limit ? Math.min(100, Math.round(box.sent_today / box.daily_limit * 100)) : 0"
                               :show-text="false" :stroke-width="5" />
                  <div class="box-meta">
                    <span>今日 {{ box.sent_today }} / {{ box.daily_limit }}</span>
                    <span v-if="box.note" class="box-note" :title="box.note">{{ box.note }}</span>
                  </div>
                </li>
              </ul>
              <div v-else class="empty">没有邮箱</div>
            </section>

            <!-- 后台 -->
            <section v-if="busyJobs.length" class="glass panel">
              <header class="panel-head"><h2>后台进行中</h2></header>
              <ul class="jobs">
                <li v-for="job in busyJobs" :key="job.label"><i class="spin" />{{ job.label }}<strong>{{ job.count }}</strong></li>
              </ul>
            </section>

            <!-- 业务助手 -->
            <section v-if="can('outreach.view_assistantthread')" class="glass panel panel--assistant">
              <header class="panel-head">
                <h2>业务助手</h2>
                <el-button size="small" type="primary" :icon="ChatDotRound" @click="go('outreach-assistant')">问助手</el-button>
              </header>
              <ul v-if="data.assistant.length" class="threads">
                <li v-for="item in data.assistant" :key="item.id" @click="go('outreach-assistant', { thread: item.id })">
                  <span>{{ item.title }}</span><em>{{ ago(item.updated_at) }}</em>
                </li>
              </ul>
            </section>
          </aside>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/workbench' as workbench;

.workbench-page { display: flex; flex-direction: column; gap: 16px; min-height: 0; overflow: auto; padding: 4px 2px 16px; }
.glass { @include workbench.glass-card; transform: none !important; }

.hello {
  display: flex; align-items: center; justify-content: space-between;
  h1 { margin: 0; font-family: var(--erp-font-display); font-size: 24px; }
  p { display: flex; align-items: center; gap: 10px; margin: 4px 0 0; color: var(--erp-color-text-secondary); font-size: 13px; }
}

.tiles, .skeleton-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.tile {
  position: relative;
  display: flex; flex-direction: column; gap: 6px; min-height: 132px; padding: 16px 18px 14px; overflow: hidden;
  color: var(--erp-color-text-primary); font: inherit; text-align: left; cursor: pointer;
  transition: transform 180ms var(--erp-motion-ease, ease), box-shadow 180ms;
  &::before { content: ''; position: absolute; inset: 0 auto 0 0; width: 4px; background: var(--tile-accent, var(--erp-color-brand)); }
  &:hover { transform: translateY(-2px) !important; box-shadow: 0 10px 28px rgb(0 0 0 / 10%); }
}
.tile--reply { --tile-accent: #2f80ed; }
.tile--reply.hot { --tile-accent: #e8590c; background: linear-gradient(135deg, color-mix(in srgb, #e8590c 10%, transparent), transparent 60%), var(--erp-glass-background); }
.tile--review { --tile-accent: #7048e8; }
.tile--leads { --tile-accent: #2b8a3e; }
.tile--send { --tile-accent: #0c8599; }
.tile-label { color: var(--erp-color-text-secondary); font-size: 13px; font-weight: 600; }
.tile-number { font-family: var(--erp-font-body); font-size: 38px; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; line-height: 1.1; small { margin-left: 2px; color: var(--erp-color-text-muted); font-size: 16px; font-weight: 500; } }
.tile-foot { display: flex; flex-wrap: wrap; gap: 6px; margin-top: auto; }
.send-row { display: flex; align-items: center; justify-content: space-between; }
.ring :deep(.el-progress-circle__path) { stroke: #0c8599 !important; }

.pill { padding: 1px 8px; border-radius: 999px; background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 11px; line-height: 18px; white-space: nowrap; }
.pill--hot { background: color-mix(in srgb, #e8590c 15%, transparent); color: #c2410c; font-weight: 600; }
.pill--warm { background: color-mix(in srgb, #f08c00 14%, transparent); color: #b45309; }
.pill--done { background: color-mix(in srgb, #2b8a3e 14%, transparent); color: #2b8a3e; }
.pill--bad { background: color-mix(in srgb, var(--el-color-danger) 14%, transparent); color: var(--el-color-danger); }
.pill--a { background: color-mix(in srgb, #2b8a3e 15%, transparent); color: #2b8a3e; font-weight: 600; }
.pill--b { background: color-mix(in srgb, #1971c2 13%, transparent); color: #1971c2; }
.pill--score { background: var(--erp-color-subtle); color: var(--erp-color-text-primary); font-weight: 600; }

.columns { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 14px; align-items: start; }
.col-main, .col-side { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.panel { padding: 14px 16px; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; h2 { margin: 0; font-size: 15px; } }
.panel-meta { color: var(--erp-color-text-muted); font-size: 12px; }
.empty { display: flex; justify-content: center; padding: 18px 0 10px; color: var(--erp-color-text-muted); font-size: 13px; }

.rows { margin: 0; padding: 0; list-style: none; }
.row {
  display: flex; align-items: center; gap: 12px; padding: 10px 6px;
  border-top: 1px solid var(--erp-color-border-subtle);
  &:first-child { border-top: 0; }
}
.row--click { cursor: pointer; border-radius: 8px; &:hover { background: var(--erp-color-hover); } }
.row-body { flex: 1; min-width: 0; }
.row-title { display: flex; align-items: center; gap: 8px; strong { overflow: hidden; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; } }
.row-time { margin-left: auto; flex: none; color: var(--erp-color-text-muted); font-size: 12px; }
.row-text { margin: 3px 0 0; overflow: hidden; color: var(--erp-color-text-secondary); font-size: 12px; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.row-actions { display: flex; flex: none; gap: 6px; }
.label-dot { flex: none; width: 9px; height: 9px; border-radius: 50%; background: var(--erp-color-border); }
.label-dot--INTERESTED { background: #e8590c; box-shadow: 0 0 0 4px color-mix(in srgb, #e8590c 18%, transparent); }
.label-dot--QUESTION { background: #f08c00; }
.grade { display: grid; flex: none; place-items: center; width: 30px; height: 30px; border-radius: 9px; font-weight: 700; color: #fff; }
.grade--A { background: #2b8a3e; }
.grade--B { background: #1971c2; }
.lang { flex: none; padding: 3px 6px; border-radius: 6px; background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 11px; font-weight: 700; }

.week { display: grid; grid-template-columns: repeat(7, 1fr) 30px; gap: 6px; align-items: end; }
.week-day { display: flex; flex-direction: column; align-items: center; gap: 4px; }
.bar-track { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 2px; width: 100%; height: 110px; cursor: default; }
.bar { width: 100%; max-width: 22px; border-radius: 4px 4px 0 0; background: #0c8599; transition: height 300ms ease; }
.bar-value { min-height: 14px; color: var(--erp-color-text-secondary); font-size: 11px; line-height: 14px; }
.week-label { color: var(--erp-color-text-muted); font-size: 11px; }
.week-reply { min-width: 20px; padding: 0 4px; border-radius: 999px; color: var(--erp-color-text-muted); font-size: 11px; text-align: center; }
.week-reply.on { background: color-mix(in srgb, #e8590c 14%, transparent); color: #c2410c; font-weight: 600; }
.week-legend { display: flex; flex-direction: column; justify-content: flex-end; gap: 4px; height: 100%; color: var(--erp-color-text-muted); font-size: 10px; span:first-child { flex: 1; } }

.boxes { display: flex; flex-direction: column; gap: 12px; margin: 0; padding: 0; list-style: none; }
.box-top { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.box-email { overflow: hidden; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.box-meta { display: flex; justify-content: space-between; gap: 8px; margin-top: 4px; color: var(--erp-color-text-muted); font-size: 11px; }
.box-note { overflow: hidden; color: var(--el-color-danger); text-overflow: ellipsis; white-space: nowrap; }
.state { flex: none; padding: 1px 7px; border-radius: 999px; font-size: 11px; }
.state--good { background: color-mix(in srgb, #2b8a3e 14%, transparent); color: #2b8a3e; }
.state--bad { background: color-mix(in srgb, var(--el-color-danger) 14%, transparent); color: var(--el-color-danger); }
.state--warn { background: color-mix(in srgb, #f08c00 14%, transparent); color: #b45309; }
.state--muted { background: var(--erp-color-subtle); color: var(--erp-color-text-muted); }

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

@media (max-width: 1200px) { .tiles, .skeleton-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .columns { grid-template-columns: 1fr; } }
@media (max-width: 640px) { .tiles, .skeleton-grid { grid-template-columns: 1fr; } .row { flex-wrap: wrap; } }
@media (prefers-reduced-motion: reduce) { .tile, .bar { transition: none; } .spin { animation: none; } }
</style>
