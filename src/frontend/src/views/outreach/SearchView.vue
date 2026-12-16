<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Connection, CopyDocument, Download, Plus, Refresh, Search, Setting } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BilingualSelect from './BilingualSelect.vue'
import SearchTermsDialog from './SearchTermsDialog.vue'
import {
  connectXfindly, createLookalikeRun, createSearchChannel, createSearchRun, deleteSearchChannel, downloadSearchRun, fetchLeadCompanies,
  fetchLeadCompany, fetchSearchPage, fetchSearchRun, outreachDate, outreachErrorMessage, refreshXfindlyAccount, removeXfindlyAccount,
  testSearchChannel, updateSearchChannel, updateSearchSettings, updateXfindlyAccount, updateXfindlyAutoLimit,
} from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { SearchChannel, SearchChannelInput, SearchChannelKind, SearchPage, SearchRun, SearchRunDetail, SearchSettingsInput, XfindlyAccount, XfindlyAutoLimit } from '@/types/outreach'

const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()
const canView = computed(() => authStore.hasPermission('outreach.view_searchsettings'))
const canEdit = computed(() => authStore.hasPermission('outreach.change_searchsettings'))
const canRun = computed(() => authStore.hasPermission('outreach.add_searchrun'))

const loading = ref(false)
const errorMessage = ref('')
const page = ref<SearchPage | null>(null)
const etag = ref<string | null>(null)
const busy = ref('')
let timer: number | undefined
const channelsOpen = ref(false)
const termsOpen = ref(false)
const settingsOpen = ref(false)
watch(settingsOpen, open => {
  if (!open && dirty.value && page.value) {
    const { updated_at: _ignored, ...values } = page.value.settings
    Object.assign(form, JSON.parse(JSON.stringify(values)))
  }
})

const form = reactive<Required<Omit<SearchSettingsInput, 'owner_id'>> & { owner_id: string | null }>({
  markets: [], products: [], buyer_types: [], exclude_domains: [], companies_per_search: 10, max_markets_per_search: 5, auto_enabled: false,
  auto_searches_per_day: 10, repeat_after_days: 30, owner_id: null,
})

const STATE: Record<string, { label: string; type: 'success' | 'info' | 'warning' | 'danger' }> = {
  READY: { label: '可用', type: 'success' },
  LINK: { label: '已启用', type: 'success' },
  DISABLED: { label: '未启用', type: 'info' },
  PAUSED: { label: '已暂停', type: 'danger' },
  NOT_READY: { label: '未就绪', type: 'warning' },
  LIMIT: { label: '已到上限', type: 'warning' },
}
const RUN_TYPE: Record<string, 'success' | 'info' | 'warning' | 'danger' | 'primary'> = {
  QUEUED: 'info', RUNNING: 'primary', DONE: 'success', FAILED: 'danger', SKIPPED: 'warning',
}
const RESULT_TYPE: Record<string, 'success' | 'info' | 'warning' | 'danger'> = {
  CREATED: 'success', DUPLICATE: 'info', EXCLUDED: 'warning', UNSOURCED: 'danger', INVALID: 'danger',
}

const searchChannel = computed(() => page.value?.channels.find(channel => channel.automated) || null)
const linkChannels = computed(() => (page.value?.channels || []).filter(channel => !channel.automated && channel.is_enabled && channel.url))
const running = computed(() => (page.value?.runs || []).some(run => ['QUEUED', 'RUNNING'].includes(run.status)))
const dirty = computed(() => {
  const saved = page.value?.settings
  if (!saved) return false
  return (Object.keys(form) as (keyof typeof form)[]).some(key => JSON.stringify(form[key]) !== JSON.stringify(saved[key]))
})
const nextAuto = computed(() => {
  const next = page.value?.next_auto
  return next?.market ? [next.market, next.product, next.buyer_type].filter(Boolean).join(' · ') : '—'
})

function apply(result: { data: SearchPage; etag: string | null }, keepForm = false) {
  page.value = result.data
  etag.value = result.etag
  if (!keepForm) {
    const { updated_at: _ignored, ...values } = result.data.settings
    Object.assign(form, JSON.parse(JSON.stringify(values)))
  }
  schedulePoll()
}

function schedulePoll() {
  window.clearTimeout(timer)
  if (running.value) timer = window.setTimeout(() => void load(true), 5000)
}

async function load(quiet = false) {
  if (!quiet) loading.value = true
  errorMessage.value = ''
  try {
    apply(await fetchSearchPage(), quiet && dirty.value)
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

async function run<T>(key: string, task: () => Promise<T>, success = '已保存'): Promise<T | null> {
  busy.value = key
  try {
    const result = await task()
    if (success) ElMessage.success(success)
    return result
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    return null
  } finally {
    busy.value = ''
  }
}

async function saveSettings() {
  if (!etag.value) return
  const result = await run('settings', () => updateSearchSettings({ ...form }, etag.value as string))
  if (result) { apply(result); settingsOpen.value = false }
  else await load()
}

async function changeChannel(channel: SearchChannel, payload: SearchChannelInput) {
  const result = await run(channel.id, () => updateSearchChannel(channel.id, payload, channel.version))
  if (result) apply(result, dirty.value)
  else await load(true)
  return Boolean(result)
}

async function testChannel(channel: SearchChannel) {
  busy.value = `test-${channel.id}`
  try {
    const result = await testSearchChannel(channel.id)
    if (result.ok) ElMessage.success(result.message)
    else ElMessage.error(result.message)
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    busy.value = ''
    await load(true)
  }
}

async function removeChannel(channel: SearchChannel) {
  try {
    await ElMessageBox.confirm(`删除「${channel.name}」？`, '删除渠道', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  const result = await run(channel.id, () => deleteSearchChannel(channel.id), '已删除')
  if (result) apply(result, dirty.value)
}

// ── 渠道设置 ──
const channelVisible = ref(false)
const channelEditing = ref<SearchChannel | null>(null)
const channelForm = reactive({ name: '', kind: 'IMPORT' as SearchChannelKind, url: '', daily_limit: 0, monthly_limit: 0, price_per_1k: '' })
const credentialForm = reactive<Record<string, string>>({})
const CREDENTIAL_LABELS: Record<string, string> = { api_key: 'API Key', client_id: 'Client ID', client_secret: 'Client Secret' }
const isFinder = computed(() => !!channelEditing.value?.credential_fields?.length || !!channelEditing.value?.oauth)
// XFindly：账号列表跟着页面数据刷新
const oauthChannel = computed(() => page.value?.channels.find(c => c.oauth && c.id === channelEditing.value?.id) || null)

async function startXfindlyConnect() {
  busy.value = 'xfindly-connect'
  try {
    const { url } = await connectXfindly()
    window.location.href = url
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    busy.value = ''
  }
}

async function changeXfindlyOwner(account: XfindlyAccount, ownerId: string | null) {
  const result = await run(account.id, () => updateXfindlyAccount(account.id, ownerId || null))
  if (result) apply(result, dirty.value)
}

async function changeAutoLimit(row: XfindlyAutoLimit, value: number | undefined) {
  const limit = Math.max(0, Math.floor(value ?? 0))
  if (limit === row.daily_limit) return
  const result = await run(`auto-${row.employee_id}`, () => updateXfindlyAutoLimit(row.employee_id, limit))
  if (result) apply(result, dirty.value)
}

async function refreshXfindly(account: XfindlyAccount) {
  const result = await run(`refresh-${account.id}`, () => refreshXfindlyAccount(account.id), '')
  if (result) apply(result, dirty.value)
  else await load(true)
}

async function removeXfindly(account: XfindlyAccount) {
  try {
    await ElMessageBox.confirm(`断开 XFindly 账号「${account.label}」？`, '断开账号', { type: 'warning', confirmButtonText: '断开', cancelButtonText: '取消' })
  } catch {
    return
  }
  const result = await run(account.id, () => removeXfindlyAccount(account.id), '已断开')
  if (result) apply(result, dirty.value)
}

function quotaText(account: XfindlyAccount) {
  const { remaining, limit } = account.quota || {}
  return remaining === null || remaining === undefined ? '—' : `${remaining} / ${limit ?? '—'}`
}

function openChannel(channel: SearchChannel | null) {
  channelEditing.value = channel
  Object.assign(channelForm, {
    name: channel?.name || '', kind: channel?.kind || 'IMPORT', url: channel?.url || '', daily_limit: channel?.daily_limit || 0,
    monthly_limit: channel?.monthly_limit || 0, price_per_1k: channel?.price_per_1k ?? '',
  })
  for (const key of Object.keys(credentialForm)) delete credentialForm[key]
  for (const field of channel?.credential_fields || []) credentialForm[field] = ''
  channelVisible.value = true
}

async function saveChannel() {
  const channel = channelEditing.value
  if (!channel) {
    if (!channelForm.name.trim()) { ElMessage.warning('请填名称'); return }
    const result = await run('new-channel', () => createSearchChannel({ name: channelForm.name.trim(), kind: channelForm.kind, url: channelForm.url.trim() }))
    if (result) { apply(result, dirty.value); channelVisible.value = false }
    return
  }
  let payload: SearchChannelInput
  if (channel.oauth) {
    payload = { daily_limit: channelForm.daily_limit, monthly_limit: channelForm.monthly_limit }
  } else if (isFinder.value) {
    payload = { daily_limit: channelForm.daily_limit, monthly_limit: channelForm.monthly_limit }
    const filled = Object.fromEntries(Object.entries(credentialForm).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v))
    if (!channel.has_credentials && Object.keys(filled).length < channel.credential_fields.length) { ElMessage.warning('请把密钥填全'); return }
    if (Object.keys(filled).length) payload.credentials = filled
  } else {
    payload = channel.automated
      ? { daily_limit: channelForm.daily_limit, monthly_limit: channelForm.monthly_limit, price_per_1k: channelForm.price_per_1k === '' ? null : String(channelForm.price_per_1k) }
      : { url: channelForm.url.trim(), ...(channel.is_builtin ? {} : { name: channelForm.name.trim() }) }
  }
  if (await changeChannel(channel, payload)) channelVisible.value = false
}

// ── 手动搜索 ──
const searchVisible = ref(false)
const searchForm = reactive<{ markets: string[]; products: string[]; buyer_types: string[]; count: number }>({
  markets: [], products: [], buyer_types: [], count: 10,
})
const countryOptions = computed(() => page.value?.options.countries || [])
// 中文名：搜索设置里存的是英文词，按内置词表配上中文；自己加的词没有中文
function withChinese(words: string[], catalog: { value: string; zh: string }[]) {
  const names = new Map(catalog.map(item => [item.value.toLowerCase(), item.zh]))
  return words.map(value => ({ value, zh: names.get(value.toLowerCase()) || '' }))
}
const productCatalog = computed(() => page.value?.options.products || [])
const buyerCatalog = computed(() => page.value?.options.buyer_types || [])
const searchProducts = computed(() => withChinese(page.value?.settings.products || [], productCatalog.value))
const searchBuyerTypes = computed(() => withChinese(page.value?.settings.buyer_types || [], buyerCatalog.value))
const maxCount = computed(() => page.value?.settings.companies_per_search || 10)
const maxMarkets = computed(() => page.value?.settings.max_markets_per_search || 5)

function splitWords(value: string | undefined) {
  return (value || '').split(',').map(word => word.trim()).filter(Boolean)
}

function openSearch(prefill?: { market?: string; product?: string; buyer_type?: string }) {
  const source = prefill || {}
  Object.assign(searchForm, {
    markets: source.market ? [source.market] : [], products: splitWords(source.product), buyer_types: splitWords(source.buyer_type),
    count: Math.min(10, maxCount.value),
  })
  searchVisible.value = true
}

async function startSearch() {
  if (!searchForm.markets.length || !searchForm.products.length) { ElMessage.warning('请选国家和品类'); return }
  const created = await run('search', () => createSearchRun({ ...searchForm }),
    searchForm.markets.length > 1 ? `已开始搜索（${searchForm.markets.length} 个国家各搜一次）` : '已开始搜索')
  if (created) { searchVisible.value = false; await load(true) }
}

// ── 找同类 ──
const similarVisible = ref(false)
const similarForm = reactive<{ seed_ids: string[]; market: string; dimensions: string[] }>({ seed_ids: [], market: '', dimensions: [] })
const seedOptions = ref<{ id: string; name: string; country_code: string }[]>([])
const seedLoading = ref(false)

async function searchSeeds(keyword: string) {
  seedLoading.value = true
  try {
    const result = await fetchLeadCompanies({ q: keyword.trim(), page_size: 20 })
    const chosen = seedOptions.value.filter(item => similarForm.seed_ids.includes(item.id))
    seedOptions.value = [...chosen, ...result.data.filter(item => !similarForm.seed_ids.includes(item.id))
      .map(item => ({ id: item.id, name: item.name, country_code: item.country_code }))]
  } catch { /* 下拉搜不到就空着 */ } finally { seedLoading.value = false }
}

function openSimilar(seed?: { id: string; name: string; country_code: string }) {
  Object.assign(similarForm, { seed_ids: seed ? [seed.id] : [], market: '', dimensions: [...(page.value?.options.lookalike_default || [])] })
  seedOptions.value = seed ? [seed] : []
  similarVisible.value = true
}

async function startSimilar() {
  if (!similarForm.seed_ids.length) { ElMessage.warning('请选参考公司'); return }
  if (!similarForm.dimensions.length) { ElMessage.warning('请选比较哪些方面'); return }
  const created = await run('similar', () => createLookalikeRun({ ...similarForm, market: similarForm.market || undefined }), '已开始搜索')
  if (created) { similarVisible.value = false; await load(true) }
}

async function openSimilarFromRoute() {
  const id = typeof route.query.similar === 'string' ? route.query.similar : ''
  if (!id) return
  try {
    const company = await fetchLeadCompany(id)
    openSimilar({ id: company.id, name: company.name, country_code: company.country_code })
  } catch (error) { ElMessage.error(outreachErrorMessage(error)) }
}

function runTitle(item: SearchRun) {
  if (item.kind === 'LOOKALIKE') return `找同类 · ${item.market} · ${item.seeds.map(seed => seed.name).join('、')}`
  return [item.market, item.product, item.buyer_type].filter(Boolean).join(' · ')
}

async function download(item: SearchRun) {
  await run(`download-${item.id}`, () => downloadSearchRun(item.id, `搜索结果 ${runTitle(item).replace(/[\\/:*?"<>|]/g, '')} ${item.created_at.slice(0, 10)}.xlsx`), '')
}

// ── 搜索结果 ──
const detailVisible = ref(false)
const detail = ref<SearchRunDetail | null>(null)
const detailTerms = computed(() => Object.values(detail.value?.search_terms || {})
  .flatMap(words => Object.entries(words).map(([english, terms]) => `${english}：${terms.join('、')}`)))

async function openRun(id: string) {
  detail.value = null
  detailVisible.value = true
  const result = await run(`run-${id}`, () => fetchSearchRun(id), '')
  if (result) detail.value = result
}

function money(value: string | null) {
  return value === null || value === undefined ? '—' : `$${Number(value).toFixed(2)}`
}

onMounted(async () => {
  if (!canView.value) return
  await load()
  if (typeof route.query.xfindly === 'string') {
    // XFindly 授权完跳回来
    if (route.query.xfindly === 'ok') ElMessage.success(`已连接 XFindly 账号：${route.query.account || ''}`)
    else ElMessage({ message: String(route.query.reason || '连接 XFindly 失败'), type: 'error', duration: 8000, showClose: true })
    const xf = page.value?.channels.find(c => c.oauth)
    if (canEdit.value && xf) { channelsOpen.value = true; openChannel(xf) }
    else clearXfindlyQuery()
  }
  if (canRun.value) void openSimilarFromRoute()
  if (canRun.value && typeof route.query.product === 'string') {
    // 从每周简报「去搜索」带过来：打开搜索框并填好
    openSearch({ market: String(route.query.market || ''), product: route.query.product, buyer_type: String(route.query.buyer_type || '') })
  }
})
// 从线索公司带着 ?similar= 跳过来：弹窗关了再把参数去掉（改地址会让页面重新加载，所以不能一打开就去掉）
function clearXfindlyQuery() {
  if (route.query.xfindly) void router.replace({ query: { ...route.query, xfindly: undefined, account: undefined, reason: undefined } })
}
watch(channelsOpen, open => { if (!open) clearXfindlyQuery() })
watch(similarVisible, open => { if (!open && route.query.similar) void router.replace({ query: { ...route.query, similar: undefined } }) })
watch(searchVisible, open => {
  if (!open && route.query.product) void router.replace({ query: { ...route.query, market: undefined, product: undefined, buyer_type: undefined } })
})
onBeforeUnmount(() => window.clearTimeout(timer))
</script>

<template>
  <section class="outreach-page search-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看全球猎手" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>全球猎手</h1></div>
          <div class="heading-actions">
            <el-button v-if="canRun" type="primary" :icon="Search" :disabled="searchChannel?.state !== 'READY'" @click="openSearch()">搜索</el-button>
            <el-button v-if="canRun" :icon="CopyDocument" :disabled="searchChannel?.state !== 'READY'" @click="openSimilar()">找同类</el-button>
            <el-button :icon="Setting" @click="settingsOpen = true">搜索设置</el-button>
            <el-button v-if="canEdit" :icon="Connection" @click="channelsOpen = true">渠道</el-button>
            <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load()">刷新</el-button>
          </div>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load()">重试</el-button></template></el-alert>

      <section v-if="page" class="summary-strip erp-list-data">
        <div class="summary-item">
          <span class="summary-label">自动搜索</span>
          <strong :class="['dot', searchChannel?.state === 'READY' ? 'dot--ok' : 'dot--off']">{{ STATE[searchChannel?.state || '']?.label || '未就绪' }}</strong>
        </div>
        <div v-if="searchChannel" class="summary-item">
          <span class="summary-label">今天</span>
          <strong>{{ searchChannel.usage.today }}<small> / {{ searchChannel.daily_limit || '不限' }}</small></strong>
        </div>
        <div class="summary-item">
          <span class="summary-label">下一次</span>
          <strong>{{ form.auto_enabled ? nextAuto : '未开启' }}</strong>
        </div>
        <div v-if="linkChannels.length" class="summary-links">
          <a v-for="channel in linkChannels" :key="channel.id" :href="channel.url" target="_blank" rel="noopener noreferrer">{{ channel.name }} ↗</a>
        </div>
      </section>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><h2>搜索记录</h2></div>
        <div class="erp-list-table-frame">
          <el-table :data="page?.runs || []" row-key="id" empty-text="还没有搜索过">
            <el-table-column label="时间" width="150"><template #default="{ row }">{{ outreachDate(row.created_at) }}</template></el-table-column>
            <el-table-column label="方式" width="76"><template #default="{ row }">{{ row.kind === 'LOOKALIKE' ? '找同类' : row.trigger_label }}</template></el-table-column>
            <el-table-column label="市场" width="70" prop="market" />
            <el-table-column label="品类" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.kind === 'LOOKALIKE' ? row.seeds.map((seed: { name: string }) => seed.name).join('、') : row.product }}</template>
            </el-table-column>
            <el-table-column label="买家类型" min-width="140" prop="buyer_type" />
            <el-table-column label="状态" width="110">
              <template #default="{ row }">
                <el-tooltip v-if="row.error" :content="row.error" placement="top"><el-tag :type="RUN_TYPE[row.status]" size="small">{{ row.status_label }}</el-tag></el-tooltip>
                <el-tag v-else :type="RUN_TYPE[row.status]" size="small">{{ row.status_label }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="找到" width="64" align="right"><template #default="{ row }">{{ row.counts.found ?? '—' }}</template></el-table-column>
            <el-table-column label="入库" width="64" align="right"><template #default="{ row }">{{ row.counts.CREATED ?? '—' }}</template></el-table-column>
            <el-table-column label="已有" width="64" align="right"><template #default="{ row }">{{ row.counts.DUPLICATE ?? '—' }}</template></el-table-column>
            <el-table-column label="排除" width="64" align="right"><template #default="{ row }">{{ row.counts.EXCLUDED ?? '—' }}</template></el-table-column>
            <el-table-column label="无来源" width="70" align="right"><template #default="{ row }">{{ row.counts.UNSOURCED ?? '—' }}</template></el-table-column>
            <el-table-column label="邮箱" width="64" align="right"><template #default="{ row }">{{ row.counts.contacts ?? '—' }}</template></el-table-column>
            <el-table-column label="搜索次数" width="84" align="right" prop="search_calls" />
            <el-table-column label="花费" width="80" align="right"><template #default="{ row }">{{ money(row.cost_usd) }}</template></el-table-column>
            <el-table-column label="发起人" width="100" prop="requested_by_name" />
            <el-table-column label="" width="112" fixed="right">
              <template #default="{ row }">
                <div class="row-actions">
                  <el-button link type="primary" :disabled="row.status !== 'DONE'" @click="openRun(row.id)">查看</el-button>
                  <el-button link type="primary" :disabled="row.status !== 'DONE'" :loading="busy === `download-${row.id}`" @click="download(row)">下载</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <AppWindowDialog v-model="channelsOpen" title="渠道" :width="1180">
        <section class="dialog-section">
        <div class="table-toolbar erp-list-toolbar">
          <span />
          <el-button v-if="canEdit" size="small" :icon="Plus" @click="openChannel(null)">添加渠道</el-button>
        </div>
        <div class="erp-list-table-frame">
          <el-table :data="page?.channels || []" row-key="id">
            <el-table-column label="渠道" min-width="170">
              <template #default="{ row }">
                <a v-if="row.url" :href="row.url" target="_blank" rel="noopener noreferrer">{{ row.name }}</a>
                <span v-else>{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="110" prop="kind_label" />
            <el-table-column label="状态" min-width="170">
              <template #default="{ row }">
                <el-tag :type="STATE[row.state]?.type" size="small">{{ STATE[row.state]?.label || row.state }}</el-tag>
                <span v-if="row.state_reason" class="state-reason">{{ row.state_reason }}</span>
              </template>
            </el-table-column>
            <el-table-column label="今天 / 本月次数" width="190" align="right">
              <template #default="{ row }">
                <template v-if="row.automated">{{ row.usage.today }}<span class="muted"> / {{ row.daily_limit || '不限' }}</span>　{{ row.usage.month }}<span class="muted"> / {{ row.monthly_limit || '不限' }}</span></template>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
            <el-table-column label="本月花费" width="100" align="right">
              <template #default="{ row }">{{ row.oauth ? `${row.usage.month_credits ?? 0} 家` : row.credential_fields?.length ? `${row.usage.month_credits ?? 0} 点` : row.automated ? money(row.usage.month_cost_usd) : '—' }}</template>
            </el-table-column>
            <el-table-column label="来源公司 / A·B 级" width="150" align="right">
              <template #default="{ row }">{{ row.companies }}<span class="muted"> / {{ row.companies_good }}</span></template>
            </el-table-column>
            <el-table-column label="最近成功" width="170">
              <template #default="{ row }">
                <span v-if="row.automated">{{ outreachDate(row.last_ok_at) }}</span>
                <el-tooltip v-if="row.last_error" :content="row.last_error" placement="top"><span class="error-mark">出错</span></el-tooltip>
              </template>
            </el-table-column>
            <el-table-column label="启用" width="80">
              <template #default="{ row }">
                <el-switch :model-value="row.is_enabled" :loading="busy === row.id" :disabled="!canEdit"
                  @change="(value: string | number | boolean) => changeChannel(row, { is_enabled: Boolean(value) })" />
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="" width="190" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openChannel(row)">设置</el-button>
                <el-button v-if="row.automated" link type="primary" :loading="busy === `test-${row.id}`" @click="testChannel(row)">测试</el-button>
                <el-button v-if="row.state === 'PAUSED'" link type="primary" @click="changeChannel(row, { resume: true })">恢复</el-button>
                <el-button v-if="!row.is_builtin" link type="danger" @click="removeChannel(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        </section>
      </AppWindowDialog>

      <AppWindowDialog v-model="settingsOpen" title="搜索设置" :width="820">
        <section class="dialog-section">
        <el-form label-width="150px" :disabled="!canEdit" @submit.prevent>
          <el-form-item label="市场"><BilingualSelect v-model="form.markets" :options="countryOptions" show-code :pinned="page?.settings.markets || []" /></el-form-item>
          <el-form-item label="品类"><BilingualSelect v-model="form.products" :options="productCatalog" allow-create /></el-form-item>
          <el-form-item label="买家类型"><BilingualSelect v-model="form.buyer_types" :options="buyerCatalog" allow-create /></el-form-item>
          <el-form-item label="当地语言词"><el-button @click="termsOpen = true">查看 / 修改</el-button></el-form-item>
          <el-form-item label="排除"><el-select v-model="form.exclude_domains" multiple filterable allow-create default-first-option collapse-tags :max-collapse-tags="30" class="wide" /></el-form-item>
          <el-form-item label="每个国家最多找"><el-input-number v-model="form.companies_per_search" :min="1" :max="30" /><span class="unit">家</span></el-form-item>
          <el-form-item label="一次最多选"><el-input-number v-model="form.max_markets_per_search" :min="1" :max="20" /><span class="unit">个国家</span></el-form-item>
          <el-form-item label="同一组合不重复搜"><el-input-number v-model="form.repeat_after_days" :min="1" :max="365" /><span class="unit">天内</span></el-form-item>
          <el-form-item label="自动搜索的负责人">
            <el-select v-model="form.owner_id" clearable filterable placeholder="没有负责人" style="width: 220px">
              <el-option v-for="item in page?.options.owners || []" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="自动搜索">
            <el-switch v-model="form.auto_enabled" />
            <span class="unit">每天</span><el-input-number v-model="form.auto_searches_per_day" :min="0" :max="200" :disabled="!form.auto_enabled || !canEdit" /><span class="unit">次</span>
            <span class="unit">下一次：{{ nextAuto }}</span>
          </el-form-item>
        </el-form>
        </section>
        <template v-if="canEdit" #footer>
          <el-button @click="settingsOpen = false">取消</el-button>
          <el-button type="primary" :loading="busy === 'settings'" :disabled="!dirty" @click="saveSettings">保存</el-button>
        </template>
      </AppWindowDialog>

      <SearchTermsDialog v-model="termsOpen" :can-edit="canEdit" />

      <AppWindowDialog v-model="channelVisible" :title="channelEditing ? `渠道设置：${channelEditing.name}` : '添加渠道'" :width="channelEditing?.oauth ? 980 : 520">
        <el-form label-width="120px" @submit.prevent>
          <template v-if="!channelEditing || !channelEditing.automated">
            <el-form-item label="名称"><el-input v-model="channelForm.name" maxlength="100" :disabled="channelEditing?.is_builtin" /></el-form-item>
            <el-form-item v-if="!channelEditing" label="类型">
              <el-radio-group v-model="channelForm.kind">
                <el-radio-button value="IMPORT">导入名单</el-radio-button><el-radio-button value="MANUAL">手动查询</el-radio-button><el-radio-button value="EMAIL_FINDER">补邮箱</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="网址"><el-input v-model="channelForm.url" maxlength="500" placeholder="https://" /></el-form-item>
          </template>
          <template v-else>
            <section v-if="channelEditing.oauth" class="xf-accounts">
              <div class="xf-head">
                <span>XFindly 账号</span>
                <el-button size="small" type="primary" :icon="Plus" :loading="busy === 'xfindly-connect'" @click="startXfindlyConnect">连接 XFindly 账号</el-button>
              </div>
              <el-table :data="oauthChannel?.accounts || []" size="small" empty-text="还没有连接账号">
                <el-table-column label="账号" min-width="150">
                  <template #default="{ row }">{{ row.label }}<span class="muted"> · {{ row.tenant_id }}</span></template>
                </el-table-column>
                <el-table-column label="给谁用" width="170">
                  <template #default="{ row }">
                    <el-select :model-value="row.owner_id || ''" size="small" placeholder="公用" :disabled="busy === row.id"
                      @change="(value: string) => changeXfindlyOwner(row, value || null)">
                      <el-option label="公用" value="" />
                      <el-option v-for="item in page?.options.owners || []" :key="item.value" :label="item.label" :value="item.value" />
                    </el-select>
                  </template>
                </el-table-column>
                <el-table-column label="今天剩余 / 上限" width="130" align="right">
                  <template #default="{ row }">{{ quotaText(row) }}</template>
                </el-table-column>
                <el-table-column label="有效期至" width="110">
                  <template #default="{ row }">{{ row.quota?.expires_at || '—' }}</template>
                </el-table-column>
                <el-table-column label="状态" min-width="130">
                  <template #default="{ row }">
                    <el-tag v-if="row.needs_reauth" type="danger" size="small">要重新连接</el-tag>
                    <el-tag v-else-if="row.exhausted" type="warning" size="small">今天额度用完</el-tag>
                    <el-tag v-else type="success" size="small">正常</el-tag>
                    <el-tooltip v-if="row.last_error" :content="row.last_error" placement="top"><span class="error-mark">出错</span></el-tooltip>
                  </template>
                </el-table-column>
                <el-table-column label="" width="130" align="right">
                  <template #default="{ row }">
                    <el-button v-if="row.needs_reauth" link type="primary" :loading="busy === 'xfindly-connect'" @click="startXfindlyConnect">重新连接</el-button>
                    <el-button v-else link type="primary" :loading="busy === `refresh-${row.id}`" @click="refreshXfindly(row)">刷新</el-button>
                    <el-button link type="danger" :disabled="busy === row.id" @click="removeXfindly(row)">断开</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </section>
            <section v-if="channelEditing.oauth" class="xf-accounts">
              <div class="xf-head"><span>核验后自动查（A、B 级）</span></div>
              <el-table :data="oauthChannel?.auto_limits || []" size="small" empty-text="没有业务员">
                <el-table-column label="业务员" min-width="120" prop="name" />
                <el-table-column label="每天最多" width="130">
                  <template #default="{ row }">
                    <el-input-number :model-value="row.daily_limit" size="small" :min="0" :max="1000" :controls="false" style="width: 80px"
                      :disabled="busy === `auto-${row.employee_id}`" @change="(value: number | undefined) => changeAutoLimit(row, value)" />
                    <span class="unit">家</span>
                  </template>
                </el-table-column>
                <el-table-column label="今天已查" width="90" align="right" prop="used_today" />
                <el-table-column label="排队中" width="80" align="right" prop="queued" />
              </el-table>
            </section>
            <el-form-item v-for="field in channelEditing.credential_fields" :key="field" :label="CREDENTIAL_LABELS[field] || field">
              <el-input v-model="credentialForm[field]" type="password" show-password autocomplete="new-password" maxlength="500"
                :placeholder="channelEditing.has_credentials ? '已保存' : ''" />
            </el-form-item>
            <el-form-item label="每天最多"><el-input-number v-model="channelForm.daily_limit" :min="0" :max="100000" /><span class="unit">次{{ isFinder ? '查询' : '搜索' }}（0 不限）</span></el-form-item>
            <el-form-item label="每月最多"><el-input-number v-model="channelForm.monthly_limit" :min="0" :max="1000000" /><span class="unit">次{{ isFinder ? '查询' : '搜索' }}（0 不限）</span></el-form-item>
            <el-form-item v-if="!isFinder" label="单价"><el-input v-model="channelForm.price_per_1k" style="width: 120px" /><span class="unit">美元 / 1000 次</span></el-form-item>
          </template>
        </el-form>
        <template #footer>
          <el-button type="primary" :loading="busy === 'new-channel' || busy === channelEditing?.id" @click="saveChannel">保存</el-button>
          <el-button @click="channelVisible = false">取消</el-button>
        </template>
      </AppWindowDialog>

      <AppWindowDialog v-model="searchVisible" title="搜索" :width="480">
        <el-form label-width="90px" @submit.prevent>
          <el-form-item label="国家">
            <BilingualSelect v-model="searchForm.markets" :options="countryOptions" show-code :limit="maxMarkets" :pinned="page?.settings.markets || []" />
          </el-form-item>
          <el-form-item label="品类"><BilingualSelect v-model="searchForm.products" :options="searchProducts" allow-create /></el-form-item>
          <el-form-item label="买家类型"><BilingualSelect v-model="searchForm.buyer_types" :options="searchBuyerTypes" allow-create /></el-form-item>
          <el-form-item label="每个国家找">
            <el-input-number v-model="searchForm.count" :min="1" :max="maxCount" /><span class="unit">家</span>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button type="primary" :loading="busy === 'search'" @click="startSearch">开始搜索</el-button>
          <el-button @click="searchVisible = false">取消</el-button>
        </template>
      </AppWindowDialog>

      <AppWindowDialog v-model="similarVisible" title="找同类" :width="560">
        <el-form label-width="90px" class="similar-form" @submit.prevent>
          <el-form-item label="参考公司">
            <el-select v-model="similarForm.seed_ids" multiple filterable remote :multiple-limit="5" :remote-method="searchSeeds"
                       :loading="seedLoading" placeholder="输入公司名或官网" class="wide" style="width: 100%" @focus="!seedOptions.length && searchSeeds('')">
              <el-option v-for="item in seedOptions" :key="item.id" :label="item.name" :value="item.id">
                <span>{{ item.name }}</span><span class="option-country">{{ item.country_code }}</span>
              </el-option>
            </el-select>
          </el-form-item>
          <el-form-item label="找哪国">
            <BilingualSelect v-model="similarForm.market" :options="countryOptions" :multiple="false" show-code placeholder="同参考公司"
                             :pinned="page?.settings.markets || []" />
          </el-form-item>
          <el-form-item label="比较方面">
            <el-checkbox-group v-model="similarForm.dimensions">
              <el-checkbox v-for="item in page?.options.lookalike_dimensions || []" :key="item.value" :value="item.value">{{ item.label }}</el-checkbox>
            </el-checkbox-group>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button type="primary" :loading="busy === 'similar'" @click="startSimilar">开始搜索</el-button>
          <el-button @click="similarVisible = false">取消</el-button>
        </template>
      </AppWindowDialog>

      <AppWindowDialog v-model="detailVisible" :title="detail ? `搜索结果：${runTitle(detail)}` : '搜索结果'" fullscreen :width="1400">
        <div v-loading="!detail" class="detail-body">
          <p v-if="detailTerms.length" class="run-notes">当地词　{{ detailTerms.join('；') }}</p>
          <p v-if="detail?.notes" class="run-notes">{{ detail.notes }}</p>
          <el-table :data="detail?.candidates || []" row-key="id" empty-text="没有找到公司" class="result-table">
            <el-table-column label="公司" min-width="180">
              <template #default="{ row }">
                <router-link v-if="row.company_id" :to="{ name: 'outreach-companies', query: { open: row.company_id } }">{{ row.name }}</router-link>
                <span v-else>{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="官网" min-width="160">
              <template #default="{ row }"><a v-if="row.website" :href="row.website" target="_blank" rel="noopener noreferrer">{{ row.domain }}</a></template>
            </el-table-column>
            <el-table-column label="国家" width="60" prop="country_code" />
            <el-table-column label="结果" width="80"><template #default="{ row }"><el-tag :type="RESULT_TYPE[row.result]" size="small">{{ row.result_label }}</el-tag></template></el-table-column>
            <el-table-column label="分级" width="60" prop="company_grade" />
            <el-table-column label="品类" min-width="200"><template #default="{ row }">{{ row.products.join('、') }}</template></el-table-column>
            <el-table-column label="邮箱" min-width="200" prop="public_email" />
            <el-table-column label="理由" min-width="380" prop="reason" />
          </el-table>
        </div>
        <template v-if="detail" #footer>
          <el-button :icon="Download" :loading="busy === `download-${detail.id}`" @click="download(detail)">下载 Excel</el-button>
          <el-button @click="detailVisible = false">关闭</el-button>
        </template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.search-page.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; }
  .heading-actions { display: flex; gap: 8px; }
  .table-card { flex: none; }
  .table-toolbar { display: flex; align-items: center; justify-content: space-between; font-size: 12px; }
  .panel { flex: none; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; }
  .wide { width: min(100%, 760px); }
  .unit { margin: 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .muted { font-size: 12px; color: var(--erp-color-text-secondary); }
  .state-reason { margin-left: 6px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .error-mark { margin-left: 6px; font-size: 12px; color: var(--el-color-danger); cursor: default; }
  .table-toolbar h2 { margin: 0; font-size: 16px; }
  .summary-strip.erp-list-data { display: flex; flex: none; flex-direction: row; flex-wrap: wrap; align-items: center; justify-content: flex-start; gap: 12px 36px; min-height: 0; padding: 14px 18px; }
  .summary-item { display: flex; flex-direction: column; gap: 2px; }
  .summary-label { font-size: 12px; color: var(--erp-color-text-secondary); }
  .summary-item strong { font-size: 15px; font-variant-numeric: tabular-nums; color: var(--el-text-color-primary); small { font-weight: 400; color: var(--erp-color-text-muted); } }
  .dot::before { content: ''; display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 50%; vertical-align: 1px; }
  .dot--ok::before { background: #2b8a3e; }
  .dot--off::before { background: #adb5bd; }
  .summary-links { display: flex; flex-wrap: wrap; gap: 8px; margin-left: auto;
    a { padding: 4px 12px; border: 1px solid var(--erp-color-border-subtle); border-radius: 999px; font-size: 13px; text-decoration: none; color: var(--erp-color-brand); }
    a:hover { border-color: var(--erp-color-brand); } }
}
.unit { margin: 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
.xf-accounts {
  margin-bottom: 18px;
  .muted { font-size: 12px; color: var(--erp-color-text-secondary); }
  .error-mark { margin-left: 6px; font-size: 12px; color: var(--el-color-danger); cursor: default; }
}
.xf-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-weight: 600; }
.row-actions { display: flex; flex-wrap: nowrap; align-items: center; gap: 12px; white-space: nowrap; .el-button + .el-button { margin-left: 0; } }
.option-country { float: right; margin: 0 18px 0 12px; font-size: 12px; color: var(--erp-color-text-secondary); }
.similar-form {
  :deep(.el-form-item .el-select.wide .el-select__wrapper.el-select__wrapper) { height: auto !important; min-height: 32px; padding-top: 3px; padding-bottom: 3px; }
  :deep(.el-form-item__content:has(.wide)) { height: auto; line-height: normal; }
}
.result-table { word-break: break-word; }
.run-notes { margin: 0 0 12px; font-size: 13px; line-height: 20px; color: var(--erp-color-text-secondary); }
.dialog-section { .table-toolbar { display: flex; justify-content: flex-end; margin-bottom: 8px; } .wide { width: min(100%, 600px); }
  :deep(.el-form .el-form-item .el-select.wide .el-select__wrapper.el-select__wrapper) { height: auto !important; min-height: 32px; padding-top: 3px; padding-bottom: 3px; }
  :deep(.el-form-item__content:has(.wide)) { height: auto; line-height: normal; } }
</style>
