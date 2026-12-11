<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { fetchWeeklyReport, generateWeeklyReport, outreachDate, outreachErrorMessage } from '@/api/outreach'
import type { WeeklyReportPage, WeeklyRow } from '@/types/outreach'

const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ search: [query: Record<string, string>] }>()

const page = ref<WeeklyReportPage | null>(null)
const week = ref('')
const loading = ref(false)
const busy = ref(false)

const report = computed(() => page.value?.report || null)
const totals = computed(() => report.value?.stats.totals)
const weeks = computed(() => {
  const list = [...(page.value?.weeks || [])]
  const last = page.value?.last_week
  if (last && page.value?.can_generate && !list.includes(last)) list.unshift(last)
  return list
})
const kpis = computed(() => {
  const t = totals.value
  if (!t) return []
  return [
    { label: '发出', value: t.sent, sub: `新开发 ${t.first} · 跟进 ${t.followups}` },
    { label: '打开', value: t.opened, sub: t.open_tracked ? `${Math.round((t.opened / t.open_tracked) * 100)}%` : '' },
    { label: '客户回信', value: t.replies, sub: t.first ? `回信率 ${((t.replies / t.first) * 100).toFixed(1)}%` : '' },
    { label: '有兴趣 / 提问', value: t.hot, sub: `有兴趣 ${t.interested} · 提问 ${t.question}`, hot: t.hot > 0 },
    { label: '退信', value: t.bounces, sub: '', bad: t.bounces > 0 && t.sent > 0 && t.bounces / t.sent > 0.03 },
    { label: '退订 / 投诉', value: t.unsubscribes, sub: '' },
    { label: '新客户', value: t.new_companies, sub: `A/B ${t.new_ab} · 搜索 ${t.searches} 次` },
    { label: 'AI 花费', value: `$${t.ai_cost_usd.toFixed(2)}`, sub: '' },
  ]
})
const tables: { key: 'country' | 'company_type' | 'product' | 'source'; label: string }[] = [
  { key: 'country', label: '国家' }, { key: 'company_type', label: '公司类型' }, { key: 'product', label: '品类' }, { key: 'source', label: '来源' },
]

function weekLabel(start: string) {
  const end = new Date(`${start}T00:00:00`)
  end.setDate(end.getDate() + 6)
  return `${start.slice(5).replace('-', '/')} – ${end.getMonth() + 1}/${end.getDate()}`
}

function rate(row: WeeklyRow) {
  return row.contacted_4w ? `${((row.replies_4w / row.contacted_4w) * 100).toFixed(0)}%` : '—'
}

async function load(value = '') {
  loading.value = true
  try {
    page.value = await fetchWeeklyReport(value)
    week.value = page.value.report?.week_start || value || page.value.last_week
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    loading.value = false
  }
}

async function pick(value: string) {
  if (page.value?.weeks.includes(value)) await load(value)
  else if (page.value) page.value = { ...page.value, report: null }
}

async function generate() {
  busy.value = true
  try {
    await generateWeeklyReport(week.value)
    await load(week.value)
    ElMessage.success('简报已生成')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = false
  }
}

watch(visible, open => { if (open) void load() }, { immediate: true })
</script>

<template>
  <AppWindowDialog v-model="visible" title="每周简报" :width="1200" fullscreen>
    <div v-loading="loading" class="weekly">
      <div class="bar">
        <el-select v-model="week" size="small" class="week-select" @change="pick">
          <el-option v-for="item in weeks" :key="item" :value="item" :label="weekLabel(item)" />
        </el-select>
        <span v-if="report" class="muted">{{ outreachDate(report.updated_at) }} 生成</span>
        <span class="spacer" />
        <el-button v-if="page?.can_generate" size="small" :loading="busy" @click="generate">{{ report ? '重新生成' : '生成' }}</el-button>
      </div>

      <el-empty v-if="page && !report" description="还没有简报" :image-size="64" />

      <template v-if="report && totals">
        <div class="kpis">
          <div v-for="item in kpis" :key="item.label" :class="['kpi', { hot: item.hot, bad: item.bad }]">
            <span class="kpi-label">{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <span v-if="item.sub" class="kpi-sub">{{ item.sub }}</span>
          </div>
        </div>

        <el-alert v-if="report.error" :title="report.error" type="warning" show-icon :closable="false" />

        <div class="ai">
          <section class="card">
            <h3>AI 总结</h3>
            <p class="summary">{{ report.summary_zh || '—' }}</p>
            <ul v-if="report.findings.length" class="findings">
              <li v-for="(line, index) in report.findings" :key="index">{{ line }}</li>
            </ul>
          </section>
          <section class="card">
            <h3>下周去哪搜</h3>
            <ul v-if="report.next_searches.length" class="next">
              <li v-for="(item, index) in report.next_searches" :key="index">
                <div class="next-head">
                  <strong>{{ item.market }}</strong>
                  <span>{{ item.product }}</span>
                  <span class="muted">{{ item.buyer_type }}</span>
                  <span class="spacer" />
                  <el-button size="small" link type="primary"
                    @click="emit('search', { market: item.market, product: item.product, buyer_type: item.buyer_type })">去搜索</el-button>
                </div>
                <p>{{ item.reason_zh }}</p>
              </li>
            </ul>
            <p v-else class="muted">—</p>
          </section>
        </div>

        <div class="tables">
          <section v-for="table in tables" :key="table.key" class="card">
            <h3>{{ table.label }}</h3>
            <el-table :data="report.stats.breakdown[table.key]" size="small" empty-text="没有数据">
              <el-table-column :label="table.label" prop="key" min-width="140" show-overflow-tooltip />
              <el-table-column label="新开发" prop="contacted" width="72" align="right" />
              <el-table-column label="回信" prop="replies" width="60" align="right" />
              <el-table-column label="有兴趣" prop="hot" width="68" align="right" />
              <el-table-column label="近 4 周回信率" width="108" align="right">
                <template #default="{ row }">{{ rate(row) }}<span class="muted"> ({{ row.replies_4w }}/{{ row.contacted_4w }})</span></template>
              </el-table-column>
            </el-table>
          </section>
        </div>

        <section v-if="report.stats.hot_replies.length" class="card">
          <h3>有兴趣 / 提问的客户</h3>
          <ul class="hot-list">
            <li v-for="(item, index) in report.stats.hot_replies" :key="index">
              <strong>{{ item.company }}</strong><span class="muted">{{ item.country }} · {{ item.label }}</span><span>{{ item.summary_zh }}</span>
            </li>
          </ul>
        </section>
      </template>
    </div>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.weekly { display: flex; flex-direction: column; gap: 14px; min-height: 200px; }
.bar { display: flex; align-items: center; gap: 10px; }
.week-select { width: 150px; }
.spacer { flex: 1; }
.muted { color: var(--erp-color-text-muted); font-size: 12px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 10px; }
.kpi { display: flex; flex-direction: column; gap: 2px; padding: 10px 12px; border-radius: 8px; background: var(--el-fill-color-light); }
.kpi strong { font-size: 22px; line-height: 28px; font-variant-numeric: tabular-nums; color: var(--el-text-color-primary); }
.kpi.hot strong { color: #a63f1f; }
.kpi.bad strong { color: var(--el-color-danger); }
.kpi-label, .kpi-sub { font-size: 12px; color: var(--erp-color-text-secondary); }
.ai { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.tables { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.card { padding: 12px 14px; border-radius: 8px; border: 1px solid var(--el-border-color-lighter); background: var(--el-bg-color); }
.card h3 { margin: 0 0 8px; font-size: 14px; color: var(--el-text-color-primary); }
.summary { margin: 0; font-size: 14px; line-height: 22px; color: var(--el-text-color-primary); }
.findings { margin: 8px 0 0; padding-left: 18px; font-size: 13px; line-height: 21px; color: var(--el-text-color-primary); }
.next { margin: 0; padding: 0; list-style: none; }
.next li { padding: 6px 0; border-top: 1px solid var(--el-border-color-lighter); font-size: 13px; }
.next li:first-child { border-top: 0; padding-top: 0; }
.next-head { display: flex; align-items: center; gap: 8px; }
.next p { margin: 2px 0 0; line-height: 20px; color: var(--erp-color-text-secondary); }
.hot-list { margin: 0; padding: 0; list-style: none; font-size: 13px; }
.hot-list li { display: flex; flex-wrap: wrap; gap: 4px 10px; padding: 4px 0; line-height: 20px; }
@media (max-width: 1000px) { .ai, .tables { grid-template-columns: 1fr; } }
</style>
