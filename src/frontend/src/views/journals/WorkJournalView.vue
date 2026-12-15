<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, ref, shallowRef, watch } from 'vue'
import { ArrowLeft, ArrowRight, DataAnalysis, Document, Refresh, Search, Warning } from '@element-plus/icons-vue'
import { ElButton, ElDatePicker, ElIcon, ElInput, ElOption, ElSelect } from 'element-plus'
import { getJournalDay, journalError } from '@/api/workJournals'
import { useAuthStore } from '@/stores/auth'
import type { SavedJournalDay, WorkJournal } from '@/types/workJournals'
import { shanghaiDate, shanghaiDateTime, shanghaiTime } from '@/views/attendance/attendancePresentation'
import JournalStatisticsDialog from './JournalStatisticsDialog.vue'

function shiftDay(value: string, offset: number) {
  const day = new Date(value + 'T00:00:00+08:00')
  day.setUTCDate(day.getUTCDate() + offset)
  return shanghaiDate(day)
}

const auth = useAuthStore()
const permitted = computed(() => auth.user?.is_superuser || auth.hasPermission('wecom.view_workjournal'))
const active = ref(true)
const today = ref(shanghaiDate())
const yesterday = computed(() => shiftDay(today.value, -1))
const date = ref(yesterday.value)
const department = ref('')
const template = ref('')
const keyword = ref('')
const saved = shallowRef<SavedJournalDay>()
const journals = computed(() => saved.value?.data ?? [])
const selectedId = ref('')
const list = ref<HTMLElement>()
const paper = ref<HTMLElement>()
const reading = ref(false)
const statistics = ref(false)
const loading = ref(false)
const failure = ref<ReturnType<typeof journalError>>()
const revision = ref(0)
const templates = computed(() => [...new Map(journals.value.filter(row => row.template_id)
  .map(row => [row.template_id, row.template])).entries()])
const departments = computed(() => [...new Set(journals.value.flatMap(row => row.departments))].sort((a, b) => a.localeCompare(b, 'zh')))
const search = computed(() => {
  const literal = keyword.value.trim().replace(/[.*+?^$()|{}\[\]\\]/g, '\\$&')
  return literal ? new RegExp('(' + literal + ')', 'iu') : null
})
const visible = computed(() => {
  const query = search.value
  return journals.value.filter(row => (!department.value || row.departments.includes(department.value))
    && (!template.value || row.template_id === template.value)
    && (!query || query.test(row.author) || row.fields.some(field => query.test(field.text))))
})
const index = computed(() => Math.max(0, visible.value.findIndex(row => row.id === selectedId.value)))
const current = computed(() => visible.value[index.value])
const denied = computed(() => !permitted.value || failure.value?.denied)
const hasFilter = computed(() => Boolean(department.value || template.value || keyword.value))
const timestamp = (seconds: number) => new Date(seconds * 1000).toISOString()

function preview(row: WorkJournal) {
  const query = search.value
  if (query) {
    for (const field of row.fields) {
      const offset = field.text.search(query)
      if (offset >= 0) return (offset > 6 ? '…' : '') + field.text.slice(Math.max(0, offset - 6), offset + 80)
    }
  }
  return row.fields.find(field => field.text.trim())?.text.slice(0, 80) || '—'
}

function segments(text: string) {
  if (!text.trim()) return ['—']
  return search.value ? text.split(search.value) : [text]
}

function resetFilters() {
  department.value = template.value = keyword.value = ''
}

function choose(position: number, focus = false) {
  const entry = visible.value[position]
  if (!entry) return
  selectedId.value = entry.id
  reading.value = true
  if (focus) nextTick(() => list.value?.querySelector<HTMLButtonElement>('[aria-current="true"]')?.focus({ preventScroll: true }))
}

function clearRecords() {
  saved.value = undefined
  selectedId.value = ''
  reading.value = statistics.value = false
}

function accessLost(error: ReturnType<typeof journalError>) {
  clearRecords()
  failure.value = error
}

watch([date, permitted, active, revision], async ([day, allow, shown, attempt], previous, onCleanup) => {
  const changed = day !== previous[0]
  if (changed || !allow) clearRecords()
  // 切走时清空日志正文，返回后只在重新获准的记录中恢复原来选中的一篇。
  if (!shown) { saved.value = undefined; statistics.value = false }
  if (!allow || !shown) return
  const request = new AbortController()
  onCleanup(() => request.abort())
  failure.value = undefined
  loading.value = true
  try {
    const version = attempt !== previous[3] ? saved.value?.etag : undefined
    const result = await getJournalDay(day, request.signal, version)
    if (request.signal.aborted) return
    saved.value = result
    if (selectedId.value && !result.data.some(row => row.id === selectedId.value)) {
      selectedId.value = ''
      reading.value = false
    }
    if (!departments.value.includes(department.value)) department.value = ''
    if (!templates.value.some(([id]) => id === template.value)) template.value = ''
  } catch (error) {
    if (request.signal.aborted) return
    failure.value = journalError(error)
    if (failure.value.denied) clearRecords()
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}, { immediate: true })

watch([keyword, template, department], () => {
  if (!visible.value.some(row => row.id === selectedId.value)) selectedId.value = ''
  reading.value = false
  if (list.value) list.value.scrollTop = 0
})
watch([current, search, reading, visible], () => {
  list.value?.querySelector('[aria-current="true"]')?.scrollIntoView?.({ block: 'nearest' })
  if (paper.value) {
    paper.value.scrollTop = 0
    paper.value.querySelector('mark')?.scrollIntoView?.({ block: 'nearest' })
  }
}, { flush: 'post' })
onDeactivated(() => { active.value = false })
onActivated(() => { today.value = shanghaiDate(); active.value = true })
</script>

<template>
  <div class="journals erp-glass-list" :class="{ reading: reading && current }">
    <section class="journal-head erp-list-filter">
      <header>
        <h1>工作日志</h1>
        <span class="source">企业微信</span>
        <time v-if="saved" class="saved-at" :datetime="saved.saved_at" title="点击刷新，从企业微信更新当天日志">
          上次保存 {{ shanghaiDateTime(saved.saved_at).slice(0, 16) }}
        </time>
        <div v-if="!denied" class="actions">
          <ElButton :icon="Refresh" aria-label="刷新" title="从企业微信刷新当天日志" :loading="loading" @click="revision++">刷新</ElButton>
          <ElButton v-if="templates.length" type="primary" :icon="DataAnalysis" :disabled="loading" @click="statistics = true">提交统计</ElButton>
        </div>
      </header>
      <div v-if="!denied" class="erp-list-filters">
        <div class="day-control">
          <ElButton :icon="ArrowLeft" aria-label="前一天" title="前一天" @click="date = shiftDay(date, -1)" />
          <ElDatePicker v-model="date" aria-label="提交日期" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD"
            :clearable="false" :editable="false" :disabled-date="(day: Date) => day > new Date(today + 'T23:59:59')"
            @visible-change="today = shanghaiDate()" />
          <ElButton :icon="ArrowRight" aria-label="后一天" title="后一天" :disabled="date >= today" @click="date = shiftDay(date, 1)" />
        </div>
        <div class="quick-days">
          <button :aria-pressed="date === yesterday" @click="date = yesterday">昨天</button>
          <button :aria-pressed="date === today" @click="date = today">今天</button>
        </div>
        <ElSelect v-model="department" aria-label="部门" class="department" placeholder="全部部门" filterable :empty-values="[null, undefined]">
          <ElOption value="" label="全部部门" />
          <ElOption v-for="name in departments" :key="name" :value="name" :label="name" :title="name" />
        </ElSelect>
        <ElSelect v-model="template" aria-label="汇报模板" class="template" placeholder="全部模板" filterable :empty-values="[null, undefined]">
          <ElOption value="" label="全部模板" />
          <ElOption v-for="[id, name] in templates" :key="id" :value="id" :label="name" :title="name" />
        </ElSelect>
        <div class="search-group">
          <ElInput v-model="keyword" class="keyword" aria-label="搜索姓名或日志内容" placeholder="搜索姓名或日志内容" :prefix-icon="Search" clearable />
          <ElButton :disabled="!hasFilter" @click="resetFilters">重置</ElButton>
        </div>
      </div>
    </section>
    <div v-if="failure && saved" class="stale" role="alert">
      <ElIcon><Warning /></ElIcon>
      <span><strong>刷新失败，仍显示上次保存的记录。</strong>{{ failure.message }}</span>
      <ElButton size="small" @click="revision++">重新读取</ElButton>
    </div>
    <section v-if="denied || !journals.length || !current" class="journal-state erp-list-surface" :aria-busy="loading">
      <template v-if="denied || (failure && !saved)">
        <ElIcon><Warning /></ElIcon>
        <h2 role="alert">{{ denied ? '当前账号无权查看工作日志' : '工作日志读取失败' }}</h2>
        <p>{{ failure?.message || '请联系管理员核对工作日志查看权限。' }}</p>
        <ElButton v-if="!denied" @click="revision++">重新读取</ElButton>
      </template>
      <template v-else-if="loading">
        <ElIcon class="is-loading"><Refresh /></ElIcon>
        <h2 role="status">正在读取工作日志…</h2>
      </template>
      <template v-else>
        <ElIcon><Document /></ElIcon>
        <h2>{{ journals.length ? '没有匹配的日志' : '当天暂无提交记录' }}</h2>
        <p>{{ journals.length ? '试试其他姓名、内容或筛选条件。' : '如有新提交，点击刷新从企业微信更新。' }}</p>
        <ElButton v-if="journals.length" @click="resetFilters">清除筛选</ElButton>
        <ElButton v-else @click="date = shiftDay(date, -1)">查看前一天</ElButton>
      </template>
    </section>
    <template v-else>
      <div class="journal-body" :aria-busy="loading">
        <aside class="journal-index erp-list-surface">
          <header><h2>提交记录</h2><span>{{ visible.length }} 篇</span></header>
          <div ref="list" class="records" aria-label="日志列表" role="region">
            <button v-for="(row, position) in visible" :key="row.id" class="record" :aria-current="current.id === row.id"
              @click="choose(position)" @keydown.down.prevent="choose(position + 1, true)" @keydown.up.prevent="choose(position - 1, true)">
              <span class="record-meta">
                <strong :title="row.author">{{ row.author }}</strong>
                <span :title="row.departments.join(' / ')">{{ row.departments.join(' / ') }}</span>
                <time :datetime="timestamp(row.submitted_at)">{{ shanghaiTime(timestamp(row.submitted_at)).slice(0, 5) }}</time>
              </span>
              <span class="record-template" :title="row.template">{{ row.template }}</span>
              <span class="preview">{{ preview(row) }}</span>
            </button>
          </div>
        </aside>
        <article class="journal-detail erp-list-surface" aria-label="日志正文">
          <header class="detail-head">
            <ElButton class="back" :icon="ArrowLeft" @click="reading = false">列表</ElButton>
            <div class="detail-title">
              <h2>{{ current.template }}</h2>
              <div class="byline"><strong>{{ current.author }}</strong><span v-if="current.departments.length">{{ current.departments.join(' / ') }}</span>
                <time :datetime="timestamp(current.submitted_at)">{{ shanghaiDateTime(timestamp(current.submitted_at)).slice(0, 16) }} 提交</time>
              </div>
            </div>
            <nav aria-label="切换日志">
              <span>{{ index + 1 }} / {{ visible.length }}</span>
              <ElButton aria-label="上一篇" title="上一篇" :icon="ArrowLeft" :disabled="!index" @click="choose(index - 1)" />
              <ElButton aria-label="下一篇" title="下一篇" :icon="ArrowRight" :disabled="index + 1 === visible.length" @click="choose(index + 1)" />
            </nav>
          </header>
          <div ref="paper" class="paper" tabindex="0">
            <section v-for="(field, i) in current.fields" :key="i" class="answer">
              <h3>{{ field.title }}</h3>
              <p><template v-for="(part, j) in segments(field.text)" :key="j"><mark v-if="j % 2">{{ part }}</mark><template v-else>{{ part }}</template></template></p>
            </section>
            <p v-if="!current.fields.length">此条汇报未返回正文字段。</p>
          </div>
        </article>
        <div v-if="loading" class="refresh-mask" role="status">正在刷新…</div>
      </div>
    </template>
    <JournalStatisticsDialog v-if="templates.length" v-model="statistics" :date="date" :templates="templates"
      :initial-template="template || current?.template_id || templates[0]![0]" @denied="accessLost" />
  </div>
</template>

<style scoped lang="scss">
.journals {
  container-type: inline-size;
  width: 100%;
  min-height: 0;
  font-size: 13px;
  --rule: 1px solid var(--erp-color-border);
}
.journals * { box-sizing: border-box; }
h1, h2, h3, p { margin: 0; }
header, .actions, .day-control, .quick-days, .search-group, nav, .byline, .record-meta { display: flex; align-items: center; gap: 8px; }
header { gap: 12px; }
.journal-head.erp-list-filter { padding: 10px 16px 14px; }
.journal-head header { flex-wrap: wrap; margin-bottom: 10px; }
.journals .journal-head h1 { font: 700 34px/44px var(--erp-font-display); }
.source {
  padding: 0 8px;
  border-radius: 12px;
  background: var(--erp-color-info-soft);
  border: 1px solid var(--erp-color-brand-light-5);
  color: var(--erp-color-brand);
  font-size: 12px;
  line-height: 22px;
}
.saved-at { color: var(--erp-color-text-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
.actions, nav, .record-meta time { margin-left: auto; }
.journals .el-button + .el-button { margin-left: 0; }
.day-control { gap: 4px; }
.day-control :deep(.el-date-editor) { width: 146px; }
.day-control :deep(.el-input__inner) { font-variant-numeric: tabular-nums; font-size: 13px; }
.journals :is(.day-control, nav) .el-button { width: 32px; padding: 0; }
.quick-days {
  gap: 0;
  background: var(--erp-input-surface);
  box-shadow: var(--erp-input-shadow), inset 0 0 0 1px var(--erp-input-border);
  border-radius: var(--erp-radius-control);
}
.quick-days button { height: 32px; padding: 0 14px; border: 0; background: none; color: var(--erp-color-text-secondary); font: inherit; white-space: nowrap; cursor: pointer; }
.quick-days button:hover { color: var(--erp-color-brand); }
.quick-days [aria-pressed="true"] { color: var(--erp-color-brand); background: var(--erp-color-selected); font-weight: 600; border-radius: var(--erp-radius-control); box-shadow: inset 0 0 0 1px var(--erp-color-brand-light-5); }
.erp-list-filters .department { width: 164px; }
.erp-list-filters .template { width: 204px; }
.search-group { min-width: 0; }
.erp-list-filters .keyword { width: 240px; }
.journal-body { display: grid; position: relative; flex: 1; min-height: 0; grid-template-columns: clamp(300px, 26%, 420px) minmax(0, 1fr); gap: 14px; }
.journal-index, .journal-detail { display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
.journal-index header { padding: 0 18px; min-height: 48px; border-bottom: var(--rule); justify-content: space-between; }
.journal-index h2 { font-size: 14px; font-weight: 600; }
.journal-index header span, .byline, nav, .record-meta span, .record-meta time, .preview {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 20px;
}
.records, .paper { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; }
.record {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 3px;
  width: 100%;
  padding: 13px 18px;
  color: inherit;
  text-align: left;
  font: inherit;
  line-height: 20px;
  border: none;
  background: transparent;
  cursor: pointer;
}
.record + .record { border-top: var(--rule); }
.record-meta strong { flex: none; max-width: 58%; font-size: 14px; font-weight: 600; }
.record-meta time, nav span { white-space: nowrap; font-variant-numeric: tabular-nums; }
.record-meta span, .record-meta strong, .record-template, .preview { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.record-template { font-size: 13px; }
.record:hover { background: var(--erp-table-hover); }
.record[aria-current="true"] { background: var(--erp-table-selected); box-shadow: inset 3px 0 var(--erp-color-brand); }
.record[aria-current="true"] strong { color: var(--erp-color-brand); }
.journals :is(.record, .quick-days button, .paper):focus-visible { outline: 2px solid var(--erp-color-focus); outline-offset: -3px; }
.detail-head { padding: 20px 28px; border-bottom: var(--rule); }
.detail-title { min-width: 0; overflow-wrap: anywhere; }
.detail-title h2 { font-size: 20px; font-weight: 600; line-height: 28px; }
.byline { margin-top: 6px; flex-wrap: wrap; gap: 4px 12px; font-size: 13px; }
.byline strong { color: var(--erp-color-text-primary); font-weight: 600; }
.byline time { font-variant-numeric: tabular-nums; }
nav { flex: none; gap: 6px; }
nav span { margin-right: 6px; }
.back { display: none; }
.paper { padding: 24px 28px 40px; overflow-wrap: anywhere; }
.answer + .answer { margin-top: 24px; }
.answer h3 { display: flex; align-items: flex-start; gap: 9px; font-size: 14px; font-weight: 600; line-height: 22px; }
.answer h3::before { content: ''; flex: none; width: 3px; height: 14px; margin-top: 4px; background: var(--erp-color-brand); border-radius: 2px; }
.answer p { max-width: 74em; margin: 7px 0 0 12px; white-space: pre-wrap; color: var(--erp-color-text-regular); font-size: 15px; line-height: 26px; }
.answer mark { color: inherit; background: var(--erp-color-warning-soft); border-bottom: 2px solid var(--erp-color-warning); }
.journal-state { display: flex; flex: 1; flex-direction: column; align-items: center; justify-content: center; min-height: 0; padding: 16px; gap: 8px; text-align: center; }
.journal-state .el-icon { font-size: 32px; color: var(--erp-color-brand); }
.journal-state h2 { font-size: 14px; font-weight: 600; }
.journal-state p { color: var(--erp-color-text-secondary); line-height: 20px; }
.stale {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-regular);
  background: var(--erp-color-warning-soft);
  line-height: 20px;
}
.stale .el-icon { flex: none; color: var(--erp-color-warning); font-size: 16px; }
.stale .el-button { flex: none; margin-left: auto; }
.refresh-mask { position: absolute; inset: 0; display: grid; place-content: center; border-radius: var(--erp-glass-radius); background: color-mix(in srgb, var(--erp-color-surface) 82%, transparent); }
@container (max-width: 1100px) {
  .erp-list-filters .department { width: 134px; }
  .erp-list-filters .template { width: 158px; }
  .erp-list-filters .keyword { width: 188px; }
  .detail-head, .paper { padding: 18px 20px; }
}
@container (max-width: 960px) {
  .day-control :deep(.el-date-editor) { width: 130px; }
  .quick-days button { padding: 0 10px; }
  .erp-list-filters .department { width: 120px; }
  .erp-list-filters .template { width: 142px; }
  .erp-list-filters .keyword { width: 174px; }
}
@container (max-width: 780px) {
  .journal-body { grid-template-columns: minmax(0, 1fr); }
  .journals:not(.reading) .journal-detail, .reading .journal-index, .reading .journal-head { display: none; }
  .back { display: inline-flex; }
  .detail-head { flex-wrap: wrap; gap: 12px; }
  .detail-title { order: 1; width: 100%; }
  .journal-head.erp-list-filter { padding: 10px 12px 12px; }
  .journal-head header { gap: 8px; }
  .journals .journal-head h1 { font-size: 24px !important; line-height: 34px !important; }
  .source, .saved-at { display: none; }
  .erp-list-filters :is(.department, .template) { flex: 1 1 118px; }
  .search-group { flex: 1 1 240px; max-width: 316px; }
  .erp-list-filters .keyword { flex: 1; }
  .actions .el-button { padding: 0 8px; }
}
@container (max-width: 380px) {
  .day-control, .quick-days, .search-group { flex: 1 1 100%; max-width: none; }
  .day-control :deep(.el-date-editor) { flex: 1; width: auto; min-width: 0; }
  .quick-days button { flex: 1; }
  .erp-list-filters :is(.department, .template) { flex-basis: calc(50% - 4px); }
  .search-group .el-button, .back { padding: 0 8px; }
  .actions .el-button:first-child { width: 32px; }
  .actions .el-button:first-child :deep(span) { display: none; }
  .detail-head, .paper { padding: 14px 12px; }
  .detail-head { gap: 8px; }
  .detail-title h2 { font-size: 18px; line-height: 25px; }
  .answer p { margin-left: 0; }
}
@container (max-width: 270px) {
  .journals .journal-head h1 { font-size: 20px !important; }
  .actions .el-button--primary :deep(.el-icon) { display: none; }
  .actions .el-button--primary :deep(span) { margin: 0; }
}
</style>
