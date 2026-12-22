<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { isAxiosError } from 'axios'
import { fetchLedgerDirectory, fetchLedgerDirectoryEntries } from '@/api/financeLedgerDirectory'
import type { DirectoryAmount, DirectoryEntriesResponse, DirectoryKind, DirectoryResponse, DirectoryYear } from '@/types/financeLedgerDirectory'
import { useAuthStore } from '@/stores/auth'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { ledgerRequestError } from './supplierLedgerDisplay'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const allowed = computed(() => auth.identityReady && (auth.user?.is_superuser || auth.hasPermission('finance.view_supplierledger')))
const identity = computed(() => auth.identityGeneration)
const years = ['2024', '2025', '2026']
const months = Array.from({length: 12}, (_, index) => String(index + 1).padStart(2, '0'))
const paymentMonths = ['11', '12']
const metrics = [
  { key: 'goods', label: '货款', kind: 'goods', original: 'source_goods' },
  { key: 'invoiced', label: '开票', kind: 'invoice' },
  { key: 'paid', label: '实付', kind: 'payment', original: 'source_paid' },
  { key: 'balance', label: '余额', kind: 'balance', original: 'source_balance' },
] as const
const monthKey = (value: string) => '2026-' + value
const moneyFormat = new Intl.NumberFormat('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: 2})
function money(value: DirectoryAmount) {
  if (value === null) return '—'
  const number = Number(value)
  if (!Number.isFinite(number)) return value
  return moneyFormat.format(Math.abs(number) < 0.005 ? 0 : number)
}
function differentAmounts(first: DirectoryAmount, second: DirectoryAmount) {
  return money(first ?? '0') !== money(second ?? '0')
}
function originalAmount(row: DirectoryYear, metric: typeof metrics[number]) {
  if (!('original' in metric)) return null
  const original = row[metric.original]
  const displayed = row[metric.key]
  return original !== null && differentAmounts(original, displayed) ? original : null
}

const textParam = (name: string) => typeof route.query[name] === 'string' ? String(route.query[name]) : ''
const accountCode = computed(() => textParam('a_code'))
const year = computed(() => textParam('a_year'))
const month = computed(() => textParam('a_month'))
const kind = computed(() => metrics.find(m => m.kind === textParam('a_kind'))?.kind)
const query = computed(() => textParam('a_q'))
const page = computed(() => Math.max(1, parseInt(textParam('a_page'), 10) || 1))
const pageSize = computed(() => [20, 50, 100].includes(Number(textParam('a_size'))) ? Number(textParam('a_size')) : 50)
const filter = ref('')
watch(query, value => { filter.value = value }, {immediate: true})
const catalog = shallowRef<DirectoryResponse>()
const entries = shallowRef<DirectoryEntriesResponse>()
const catalogError = ref('')
const entriesError = ref('')
const pendingCatalog = ref(false)
const pendingEntries = ref(false)
const refreshCatalog = ref(0)
const refreshEntries = ref(0)
const selected = computed(() => catalog.value?.data.find(row => row.code === accountCode.value))
const settlementDetail = computed(() => {
  const period = textParam('a_settlement')
  if (period === month.value && year.value === '2026' && kind.value === 'payment') return selected.value?.settlements[monthKey(period)]
})
const canNavigate = computed(() => selected.value?.party_id && selected.value.party_type)
const erpTarget = computed(() => {
  const row = selected.value
  if (!row?.party_id || !row.party_type) return { name: 'finance-supplier-ledger', query: {view: 'monthly'} }
  return { name: 'finance-supplier-ledger', query: {
    ...route.query, view:'monthly', [row.party_type === 'FACTORY' ? 'factory_id' : 'supplier_id']: row.party_id,
  } }
})
const periodLabel = computed(() => year.value && kind.value === 'balance' ? '截至 ' + year.value + ' 年末' : [year.value && year.value + ' 年', month.value && Number(month.value) + ' 月'].filter(Boolean).join(' '))
const scopeTitle = computed(() => [periodLabel.value, metrics.find(m => m.kind === kind.value)?.label].filter(Boolean).join(' · ') || '全部流水')

function navigate(change: LocationQueryRaw) {
  void router.push({name: 'finance-supplier-ledger', query: {...route.query, view:'directory', ...change}})
}
function openAccount(code: string, period?: string, periodMonth?: string, metric?: DirectoryKind, settlement?: string) {
  navigate({a_code:code, a_year:period, a_month:periodMonth, a_kind:metric, a_settlement:settlement, a_q:undefined, a_page:undefined, a_size:undefined})
}
function showCatalog() {
  void router.push({ name: 'finance-supplier-ledger', query: { view: 'directory' } })
}
function searchEntries() {
  const input = filter.value.trim()
  if (input === query.value && page.value === 1) refreshEntries.value++
  else navigate({a_q:input || undefined, a_page:undefined})
}

function errorText(error: unknown, fallback: string) {
  if (isAxiosError(error) && error.response?.status === 403) return '无权查看供应商往来明细。'
  if (isAxiosError(error) && error.response?.status === 404) return '未找到该单位的明细或所选页，请返回往来目录。'
  return ledgerRequestError(error, fallback)
}
watch([allowed, identity, refreshCatalog], async ([canRead], _, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  catalog.value = undefined
  catalogError.value = ''
  pendingCatalog.value = !!canRead
  if (!canRead) return
  try {
    const result = await fetchLedgerDirectory(controller.signal)
    if (!controller.signal.aborted) catalog.value = result
  } catch (error) {
    if (!controller.signal.aborted) catalogError.value = errorText(error, '原表目录加载失败。')
  } finally {
    if (!controller.signal.aborted) pendingCatalog.value = false
  }
}, {immediate:true})
watch([allowed, identity, accountCode, year, month, kind, query, page, pageSize, refreshEntries], async (_, __, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  entries.value = undefined
  entriesError.value = ''
  pendingEntries.value = !!(allowed.value && accountCode.value)
  if (!pendingEntries.value) return
  try {
    const response = await fetchLedgerDirectoryEntries(accountCode.value, {
      year:year.value || undefined, month:month.value || undefined, kind:kind.value, q:query.value || undefined,
      page:page.value, page_size:pageSize.value,
    }, controller.signal)
    if (!controller.signal.aborted) entries.value = response
  } catch (error) {
    if (!controller.signal.aborted) entriesError.value = errorText(error, '原表明细加载失败。')
  } finally {
    if (!controller.signal.aborted) pendingEntries.value = false
  }
}, {immediate:true})
</script>

<template>
  <section class="erp-glass-list ledger-directory" aria-label="供应商往来明细">
    <section v-glass-spotlight class="erp-list-filter">
      <div class="erp-list-heading">
        <h1>{{ accountCode ? (selected?.name || entries?.meta.name || '往来单位明细') : '供应商往来目录' }}</h1>
        <div v-if="allowed" class="directory-actions">
          <ElButton v-if="accountCode" @click="showCatalog">返回往来目录</ElButton>
          <RouterLink v-if="!accountCode || canNavigate" class="erp-ledger-link" :to="erpTarget">{{ accountCode ? '查看该户 ERP 往来' : 'ERP 月度往来' }}</RouterLink>
        </div>
      </div>
      <div v-if="allowed && !accountCode" class="erp-list-filters">
        <label>往来单位
          <ElSelect :model-value="''" aria-label="选择往来单位" placeholder="选择往来单位"
            :loading="pendingCatalog" filterable class="account-picker" @change="openAccount">
            <ElOption v-for="row in catalog?.data" :key="row.code" :value="row.code" :label="row.name" />
          </ElSelect>
        </label>
        <span v-if="catalog" class="source-caption">来源 {{ catalog.meta.source_name }} · 目录</span>
      </div>
      <form v-else-if="allowed" class="erp-list-filters" @submit.prevent="searchEntries">
        <span>{{ scopeTitle }}</span>
        <ElButton v-if="year || kind || month" link @click="openAccount(accountCode)">查看全部流水</ElButton>
        <ElInput v-model="filter" aria-label="查询原表明细" placeholder="单号、品名、规格或原行号" clearable class="detail-search" @clear="searchEntries" />
        <ElButton native-type="submit">查询</ElButton>
        <span v-if="catalog" class="source-caption">来源 {{ catalog.meta.source_name }}</span>
      </form>
    </section>

    <section v-loading="accountCode ? pendingEntries : pendingCatalog" class="erp-list-data">
      <ElAlert v-if="!allowed" type="warning" :closable="false" title="无权查看供应商往来明细。" />
      <ElAlert v-if="allowed && catalogError" type="error" :closable="false" :title="catalogError">
        <ElButton link @click="refreshCatalog++">重新读取目录</ElButton>
      </ElAlert>
      <ElAlert v-if="allowed && accountCode && entriesError" type="error" :closable="false" :title="entriesError">
        <ElButton link @click="refreshEntries++">重新读取明细</ElButton>
      </ElAlert>
      <template v-if="allowed && !accountCode && catalog">
        <div class="directory-frame" tabindex="0" aria-label="可滚动的原表目录">
          <table class="directory-grid" aria-label="供应商往来目录">
            <thead>
              <tr>
                <th rowspan="2" scope="col" class="fixed-name">往来单位</th>
                <th v-for="heading in ['类别','物料名称','结账周期','备注']" :key="heading" rowspan="2" scope="col">{{ heading }}</th>
                <th v-for="period in years" :key="period" colspan="4" scope="colgroup">{{ period }} 年</th>
                <th colspan="12" scope="colgroup">2026 年各月货款</th>
                <th rowspan="2" scope="col">应付账款</th>
                <th v-for="m in paymentMonths" :key="m" colspan="5" scope="colgroup">{{ Number(m) }} 月付款记录</th>
              </tr>
              <tr>
                <template v-for="period in years" :key="period">
                  <th v-for="metric in metrics" :key="metric.key" scope="col">{{ metric.label }}</th>
                </template>
                <th v-for="m in months" :key="m" scope="col">{{ Number(m) }} 月</th>
                <template v-for="m in paymentMonths" :key="m">
                  <th v-for="heading in ['申请金额','原付款栏','计划未付','实际已付','备注']" :key="heading" scope="col">{{ heading }}</th>
                </template>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in catalog.data" :key="row.code">
                <th scope="row" class="fixed-name"><button class="account-link" :title="row.name" @click="openAccount(row.code)">{{ row.name }}</button></th>
                <td>{{ row.category || '—' }}</td><td>{{ row.material || '—' }}</td><td>{{ row.terms || '—' }}</td><td class="note-cell">{{ row.note || '—' }}</td>
                <template v-for="period in years" :key="period">
                  <td v-for="metric in metrics" :key="metric.key" class="money-cell">
                    <button v-if="row.years[period]![metric.key] !== null" class="number-link" :title="period + ' 年' + metric.label"
                      @click="openAccount(row.code, period, undefined, metric.kind)">{{ money(row.years[period]![metric.key]) }}</button>
                    <span v-else>—</span>
                    <small v-if="metric.key === 'invoiced' && differentAmounts(row.years[period]!.dated_invoiced, row.years[period]!.invoiced)">
                      <button class="number-link" @click="openAccount(row.code, period, undefined, 'invoice')">按开票日期 {{ money(row.years[period]!.dated_invoiced) }}</button>
                    </small>
                    <small v-if="originalAmount(row.years[period]!, metric) !== null">原表 {{ money(originalAmount(row.years[period]!, metric)) }}</small>
                  </td>
                </template>
                <td v-for="m in months" :key="m" class="money-cell">
                  <button v-if="row.months[monthKey(m)] != null" class="number-link" :title="'2026 年 ' + Number(m) + ' 月货款'"
                    @click="openAccount(row.code, '2026', m, 'goods')">{{ money(row.months[monthKey(m)]!) }}</button>
                  <span v-else>—</span>
                </td>
                <td class="money-cell"><button v-if="row.payable !== null" class="number-link" @click="openAccount(row.code)">{{ money(row.payable) }}</button><span v-else>—</span></td>
                <template v-for="m in paymentMonths" :key="m">
                  <td class="money-cell">{{ money(row.settlements[monthKey(m)]!.requested) }}</td>
                  <td class="money-cell">{{ money(row.settlements[monthKey(m)]!.source_paid) }}</td>
                  <td class="money-cell">{{ money(row.settlements[monthKey(m)]!.planned) }}</td>
                  <td class="money-cell">
                    <button v-if="row.settlements[monthKey(m)]!.paid !== null" class="number-link" :title="Number(m) + ' 月实付明细'"
                      @click="openAccount(row.code, '2026', m, 'payment', m)">{{ money(row.settlements[monthKey(m)]!.paid) }}</button><span v-else>—</span>
                  </td>
                  <td class="note-cell">{{ row.settlements[monthKey(m)]!.note || '—' }}</td>
                </template>
              </tr>
            </tbody>
            <tfoot>
              <tr>
                <th scope="row" class="fixed-name">合计</th><td colspan="28"></td>
                <td class="money-cell">{{ money(catalog.meta.totals.payable) }}</td>
                <template v-for="m in paymentMonths" :key="m">
                  <td v-for="key in (['requested', 'source_paid', 'planned', 'paid'] as const)" :key="key" class="money-cell">{{ money(catalog.meta.totals.settlements[monthKey(m)]![key]) }}</td>
                  <td></td>
                </template>
              </tr>
            </tfoot>
          </table>
          <div v-if="!catalog.data.length" class="directory-empty">暂无目录记录</div>
        </div>
        <footer class="erp-list-footer">
          <span>共 {{ catalog.meta.total }} 条目录记录</span>
          <strong>应付账款合计 {{ money(catalog.meta.totals.payable) }} 元</strong>
        </footer>
      </template>
      <template v-else-if="allowed && accountCode && entries">
        <ElAlert v-if="settlementDetail" :type="differentAmounts(settlementDetail.paid, settlementDetail.month_paid) ? 'warning' : 'info'" :closable="false"
          :title="Number(month) + ' 月目录付款栏实付 ' + money(settlementDetail.paid) + ' 元，按实际付款日期当月合计 ' + money(settlementDetail.month_paid) + ' 元'">
          <span v-if="settlementDetail.review_note">{{ settlementDetail.review_note }}</span>
          <span v-if="settlementDetail.source_matches"> 原表单元格 {{ settlementDetail.source_matches.replaceAll(accountCode + '!', '') }}</span>
        </ElAlert>
        <ElAlert v-if="kind === 'invoice' && year && entries.meta.directory_invoiced !== undefined && entries.meta.detail_invoiced !== undefined && differentAmounts(entries.meta.directory_invoiced, entries.meta.detail_invoiced)"
          type="warning" :closable="false" :title="year + ' 年目录开票 ' + money(entries.meta.directory_invoiced) + ' 元，按开票日期合计 ' + money(entries.meta.detail_invoiced) + ' 元'" />
        <div class="directory-frame" tabindex="0" aria-label="可滚动的逐笔明细">
          <table class="directory-grid entry-grid" aria-label="往来单位逐笔明细">
            <thead><tr>
              <th v-for="heading in ['原表行','生产任务单号','收货日期','原单号','品名','规格','颜色','直／弯','长','宽／直径','长度','数量','计量','单价','货款','计入余额货款','开票日期','发票号码','开票金额','实际付款日期','实付金额','手续费','行末余额','备注','原行处理情况','核对说明']" :key="heading" scope="col">{{ heading }}</th>
            </tr></thead>
            <tbody>
              <tr v-for="line in entries.data" :key="line.source_row">
                <th scope="row">{{ line.source_row }}</th>
                <td>{{ line.task_number || '—' }}</td><td>{{ line.business_date || line.source_business_date || '—' }}</td>
                <td>{{ line.document_number || '—' }}</td><td>{{ line.item || '—' }}</td><td>{{ line.specification || '—' }}</td>
                <td>{{ line.color || '—' }}</td><td>{{ line.shape || '—' }}</td>
                <td>{{ line.length ?? '—' }}</td><td>{{ line.width ?? '—' }}</td><td>{{ line.stock_length ?? '—' }}</td>
                <td>{{ line.quantity ?? '—' }} <small v-if="line.quantity !== null && line.quantity_label && line.quantity_label !== '数量'">{{ line.quantity_label }}</small></td>
                <td>{{ line.measure ?? line.measure_text ?? '—' }} <small v-if="line.measure !== null || line.measure_text">{{ line.measure_label }}</small></td><td>{{ line.unit_price ?? '—' }}</td>
                <td class="money-cell">{{ money(line.goods) }}</td>
                <td class="money-cell">
                  {{ money(line.balance_goods) }}<small v-if="line.balance_basis">原表 {{ line.balance_basis }} 列</small>
                  <template v-if="line.order_pricing">
                    <small v-if="line.order_pricing.production">生产单 {{ line.order_pricing.production }}</small>
                    <small v-if="line.order_pricing.usage">单用量 {{ line.order_pricing.usage }}</small>
                    <small v-if="line.order_pricing.area">平方 {{ line.order_pricing.area }}</small>
                  </template>
                </td>
                <td>{{ line.invoice_date || '—' }}</td><td>{{ line.invoice_number || '—' }}</td><td class="money-cell">{{ money(line.invoiced) }}</td>
                <td>{{ line.payment_date || '—' }}<small v-if="line.source_payment_date && line.source_payment_date !== line.payment_date">原表 {{ line.source_payment_date }}</small></td>
                <td class="money-cell">{{ money(line.paid) }}</td><td class="money-cell">{{ money(line.fee) }}</td><td class="money-cell">{{ money(line.balance) }}</td>
                <td class="note-cell">{{ line.note || '—' }}</td><td class="note-cell">{{ line.handling || '—' }}</td><td class="note-cell">{{ line.review_note || '—' }}</td>
              </tr>
            </tbody>
          </table>
          <div v-if="!entries.data.length" class="directory-empty">本次筛选没有原表明细</div>
        </div>
        <footer class="erp-list-footer">
          <span>共 {{ entries.meta.total }} 行</span>
          <ElPagination :current-page="page" :page-size="pageSize" :total="entries.meta.total" :page-sizes="[20,50,100]" :pager-count="5" layout="sizes, prev, pager, next"
            @update:current-page="navigate({a_page:$event})" @update:page-size="navigate({a_size:$event, a_page:undefined})" />
        </footer>
      </template>
    </section>
  </section>
</template>

<style scoped lang="scss">
.directory-actions { margin-inline-start: auto; display: flex; align-items: center; gap: 16px; }
.account-picker { width: min(310px, 70vw); }
.detail-search { width: min(280px, 65vw); }
.source-caption, .directory-grid small { color: var(--erp-color-text-secondary); font-size: 12px; }
.directory-frame { flex: 1; min-width: 0; min-height: 0; overflow: auto; border: 1px solid var(--erp-table-border); border-radius: 8px; }
.directory-grid { border-spacing: 0; width: max-content; min-width: 100%; font-size: 13px; color: var(--erp-table-text); }
.directory-grid :is(th,td) { padding: 7px 12px; min-width: 72px; height: 38px; box-sizing: border-box; text-align: left; border-inline-end: 1px solid var(--erp-table-border); border-block-end: 1px solid var(--erp-table-border); background: var(--erp-table-background); }
.directory-grid thead { position: sticky; top: 0; z-index: 3; }
.directory-grid thead th { text-align: center; white-space: nowrap; color: var(--erp-table-header-text); background: var(--erp-table-header-background); font-weight: 600; }
.directory-grid tfoot { position: sticky; bottom: 0; z-index: 2; }
.directory-grid tfoot :is(th,td) { background: var(--erp-table-header-background); font-weight: 600; border-block-start: 1px solid var(--erp-table-border); }
.directory-grid tbody tr:hover > * { background: var(--erp-table-hover); }
.directory-grid .money-cell { text-align: right; white-space: nowrap; min-width: 106px; font-variant-numeric: tabular-nums; }
.directory-grid small { display: block; font-weight: normal; }
.directory-grid .fixed-name, .entry-grid tr > :first-child { position: sticky; left: 0; z-index: 1; }
.directory-grid .fixed-name { width: 200px; min-width: 200px; max-width: 200px; }
.directory-grid .note-cell { max-width: 320px; white-space: pre-wrap; overflow-wrap: anywhere; }
.directory-grid .account-link, .directory-grid .number-link { border: 0; padding: 0; background: none; font: inherit; color: inherit; cursor: pointer; }
.directory-grid .account-link, .erp-ledger-link { color: var(--erp-color-brand); text-decoration: none; text-align: left; }
.directory-grid button:hover, .erp-ledger-link:hover { text-decoration: underline; color: var(--erp-color-brand); }
.entry-grid tbody th { white-space: nowrap; font-weight: normal; }
.directory-empty { text-align: center; padding: 25px; }
@media (max-width: 650px) { .directory-grid .fixed-name { position: static; } .ledger-directory .erp-list-heading { flex-wrap: wrap; } }
</style>
