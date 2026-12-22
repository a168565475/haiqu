<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { isAxiosError } from 'axios'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { createClientUuid } from '@/utils/clientUuid'
import { confirmManualPayable, createManualPayable, getManualPayable, listManualPayables,
  manualOptions, priceManualPayable } from '@/api/financeManualPayables'
import type { ManualPayable, ManualPayableInput, ManualPayableInputLine, ManualPayableOptions,
  ManualPricingLine } from '@/types/financeManualPayables'
import PayableReconciliation from './PayableReconciliation.vue'
import { ledgerMoney, ledgerToday, ledgerRequestError } from './supplierLedgerDisplay'
import { moneyCents, moneyText, totalCents } from './goodsAmounts'

const props = defineProps<{
  showList: boolean
  defaultPartyType?: 'suppliers' | 'factories'
  filterPartyType?: 'SUPPLIER' | 'FACTORY'
  externalQuery?: string
  hideToolbar?: boolean
}>()
const emit = defineEmits<{ clearSearch: [] }>()
const manualStatusLabels: Record<string, string> = {
  DRAFT: '待确认',
  CONFIRMED: '待付款',
  WAITING_PAYMENT: '待付款',
  PARTIALLY_PAID: '部分已付',
  PAID: '已结清',
}
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const allowed = (op: 'add' | 'change' | 'confirm') => auth.user?.is_superuser || auth.hasPermission(`finance.${op}_purchasepayable`)
const list = ref<ManualPayable[]>([])
const options = ref<ManualPayableOptions>({ suppliers: [], factories: [] })
const page = ref(1)
const total = ref(0)
const pageSize = ref(20)
const search = ref('')
const query = ref('')
const refresh = ref(0)
const loading = ref(false)
const listError = ref('')
const error = ref('')
const saving = ref(false)
const loadingOptions = ref(false)
const loadingDetail = ref(false)
const detail = ref<ManualPayable>()
const detailId = ref('')
watch(() => route.query.manual_id, id => { detailId.value = typeof id === 'string' ? id : '' }, { immediate: true })
const creating = ref(false)
const partyType = ref<'suppliers' | 'factories'>('suppliers')
const party = ref('')
const date = ref('')
const number = ref('')
const note = ref('')
const lines = ref<ManualPayableInputLine[]>([])
const priceLines = ref<ManualPricingLine[]>([])
const priceDirty = ref(false)
const etag = ref('')
const readVersion = ref(0)
let key = ''
const retryInput = ref<ManualPayableInput>()
const disabled = computed(() => saving.value || !!retryInput.value)

type CellKey = Exclude<keyof ManualPayableInputLine, 'line_number'>
const columns: { key: CellKey; label: string; required?: boolean; numeric?: boolean; placeholder?: string }[] = [
  { key: 'task_number', label: '生产任务单号', placeholder: '如 HT26205' },
  { key: 'item_name', label: '品名', required: true },
  { key: 'specification', label: '规格' },
  { key: 'quantity', label: '数量', required: true, numeric: true },
  { key: 'unit', label: '单位', required: true, placeholder: '支/米' },
  { key: 'unit_price', label: '单价', numeric: true },
  { key: 'amount', label: '金额', numeric: true },
]
const grid = ref<HTMLTableElement>()

function newLine(): ManualPayableInputLine {
  return { line_number: 0, task_number: '', item_name: '', specification: '', quantity: '', unit: '', unit_price: null, amount: null }
}

function decimalText(value: string | null) {
  return (value ?? '').trim().replace(/^\.(?=\d)/, '0.').replace(/^(\d+)\.$/, '$1')
}

function scaledValue(value: string | null) {
  const match = /^(\d{1,14})(?:\.(\d{1,4}))?$/.exec(decimalText(value))
  return match ? BigInt(match[1] + (match[2] ?? '').padEnd(4, '0')) : null
}

// 原单手填金额优先。数量、单价各保留四位小数，相乘后逐行四舍五入到分。
function lineAmount(line: ManualPayableInputLine) {
  if (line.amount?.trim()) return decimalText(line.amount)
  const quantity = scaledValue(line.quantity)
  const price = scaledValue(line.unit_price)
  if (!quantity || price === null) return null
  return moneyText((quantity * price + 500_000n) / 1_000_000n)
}

const filledLines = computed(() => lines.value.filter(line => columns.some(({ key }) => line[key]?.trim())))
const summary = computed(() => {
  const amounts = filledLines.value.map(lineAmount).filter((v): v is string => v !== null)
  return { pending: filledLines.value.length - amounts.length, cents: totalCents(amounts) }
})

async function focusCell(row: number, col: number) {
  await nextTick()
  const input = grid.value?.tBodies[0]?.rows[row]?.cells[col + 1]?.querySelector('input')
  if (!input) return
  input.focus({ preventScroll: true })
  input.select()
  input.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
}

function addRows(count: number) {
  const first = lines.value.length
  lines.value.push(...Array.from({ length: count }, newLine))
  void focusCell(first, 0)
}

function navigate(event: KeyboardEvent, row: number, col: number) {
  if (disabled.value || event.isComposing || event.keyCode === 229 || event.ctrlKey || event.altKey || event.metaKey) return
  if (event.shiftKey && event.key.startsWith('Arrow')) return
  switch (event.key) {
    case 'ArrowLeft': col--; break
    case 'ArrowRight': col++; break
    case 'ArrowUp': row--; break
    case 'ArrowDown': row++; break
    case 'Enter':
      row += event.shiftKey ? -1 : 1
      if (row === lines.value.length) lines.value.push(newLine())
      break
    case 'Tab': {
      const index = row * columns.length + col + (event.shiftKey ? -1 : 1)
      if (index < 0 || index >= lines.value.length * columns.length) return
      row = Math.floor(index / columns.length)
      col = index % columns.length
      break
    }
    default: return
  }
  event.preventDefault()
  event.stopPropagation()
  if (row >= 0 && row < lines.value.length && col >= 0 && col < columns.length) void focusCell(row, col)
}

// Excel 用双引号包裹含换行或制表符的单元格，单行输入框内将这些分隔符显示为空格。
function clipboardRows(text: string) {
  const rows: string[][] = [[]]
  const source = text.replace(/\r\n?/g, '\n').replace(/\n$/, '')
  let value = ''
  let quoted = false
  for (let i = 0; i < source.length; i++) {
    const char = source[i]
    if (quoted) {
      if (char === '"' && source[i + 1] === '"') { value += '"'; i++ }
      else if (char === '"') quoted = false
      else value += char === '\t' || char === '\n' ? ' ' : char
    } else if (char === '"' && !value) {
      quoted = true
    } else if (char === '\t' || char === '\n') {
      rows[rows.length - 1].push(value)
      value = ''
      if (char === '\n') rows.push([])
    } else value += char
  }
  if (quoted) return null
  rows[rows.length - 1].push(value)
  return rows
}

function pasteCells(event: ClipboardEvent, row: number, col: number) {
  const text = event.clipboardData?.getData('text/plain')
  if (disabled.value || !text || !/[\t\r\n]/.test(text)) return
  event.preventDefault()
  const rows = clipboardRows(text)
  if (!rows) {
    ElMessage.warning('粘贴内容中的双引号不成对，请检查后重新复制。')
    return
  }
  if (rows.some(cells => cells.length + col > columns.length)) {
    ElMessage.warning('粘贴列数超出表格，请重新选择起始单元格或减少列数。')
    return
  }
  rows.forEach((cells, offset) => {
    if (row + offset >= lines.value.length) lines.value.push(newLine())
    const line = lines.value[row + offset]
    cells.forEach((cell, index) => {
      const { key, numeric } = columns[col + index]
      let value = cell.trim()
      if (numeric) {
        value = value.replace(/^[¥￥]\s*/, '')
        if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(value)) value = value.replaceAll(',', '')
      }
      if (key === 'amount' || key === 'unit_price') line[key] = value || null
      else line[key] = value
    })
  })
}

function showError(e: unknown, fallback: string) {
  const details = isAxiosError(e) && e.response?.data?.error?.details
  function values(v: unknown): string[] {
    if (typeof v === 'string') return [v]
    return v && typeof v === 'object' ? Object.values(v).flatMap(values) : []
  }
  return values(details).join('；') || ledgerRequestError(e, fallback)
}
watch(() => props.externalQuery, val => {
  if (val !== undefined) {
    query.value = val.trim()
    page.value = 1
    refresh.value++
  }
})
function applySearch() { query.value = search.value.trim(); page.value = 1; refresh.value++ }
watch(() => [page.value, query.value, refresh.value, props.showList] as const, async ([p, q, , visible], _, cleanup) => {
  if (!visible) return
  const request = new AbortController(); cleanup(() => request.abort())
  loading.value = true; listError.value = ''
  try {
    const res = await listManualPayables(p, q, request.signal, props.filterPartyType ? { party_type: props.filterPartyType } : undefined)
    list.value = res.data; total.value = res.meta.total; pageSize.value = res.meta.page_size
  } catch (e) { if (!request.signal.aborted) listError.value = showError(e, '手录应付加载失败') }
  finally { if (!request.signal.aborted) loading.value = false }
}, { immediate: true })
function applyDocument(response: Awaited<ReturnType<typeof getManualPayable>>) {
  detail.value = response.record; etag.value = response.etag; priceDirty.value = false
  priceLines.value = response.record.lines.map(l => ({ id: l.id, unit_price: l.unit_price, amount: l.amount }))
}
watch(() => [detailId.value, readVersion.value] as const, async ([id], _, cleanup) => {
  const req = new AbortController(); cleanup(() => req.abort())
  detail.value = undefined; priceLines.value = []; error.value = ''; loadingDetail.value = false
  if (!id) return
  creating.value = false; loadingDetail.value = true
  try { const res = await getManualPayable(id, req.signal); if (!req.signal.aborted) applyDocument(res) }
  catch (e) { if (!req.signal.aborted) error.value = showError(e, '应付详情加载失败') }
  finally { if (!req.signal.aborted) loadingDetail.value = false }
}, { immediate: true })
function open(id: string) { detailId.value = id }
function close() {
  if (saving.value) return
  creating.value = false; error.value = ''; retryInput.value = undefined
  detailId.value = ''
  if (route.query.manual_id) void router.replace({ query: { ...route.query, manual_id: undefined } })
}
async function loadOptions() {
  loadingOptions.value = true; error.value = ''
  try { options.value = await manualOptions() }
  catch (e) { error.value = showError(e, '往来单位加载失败') }
  finally { loadingOptions.value = false }
}
function begin() {
  if (saving.value || !allowed('add')) return
  error.value = ''; detailId.value = ''
  key = createClientUuid()
  partyType.value = props.defaultPartyType ?? 'suppliers'; party.value = ''; date.value = ledgerToday()
  number.value = ''; note.value = ''
  lines.value = Array.from({ length: 30 }, newLine)
  options.value = { suppliers: [], factories: [] }
  creating.value = true; retryInput.value = undefined
  void loadOptions()
}
function validateEntry(andConfirm: boolean) {
  if (!party.value || !date.value) return '请选择往来单位和收货日期。'
  if (!filledLines.value.length) return '请至少填写一行品名、数量和单位。'
  for (const line of filledLines.value) {
    function issue(field: CellKey, message: string) {
      const row = lines.value.indexOf(line)
      void focusCell(row, columns.findIndex(col => col.key === field))
      return `第 ${row + 1} 行${message}`
    }
    if (!line.item_name.trim()) return issue('item_name', '请填写品名。')
    if (!scaledValue(line.quantity)) return issue('quantity', '数量须大于 0，最多 14 位整数、4 位小数。')
    if (!line.unit.trim()) return issue('unit', '请填写单位。')
    if (line.unit_price?.trim() && scaledValue(line.unit_price) === null) {
      return issue('unit_price', '单价须为非负数，最多 14 位整数、4 位小数。')
    }
    const amount = lineAmount(line)
    if (amount !== null && moneyCents(amount) === null) return issue('amount', '金额须为非负数，最多 20 位整数、2 位小数。')
    if (andConfirm && amount === null) return issue('unit_price', '请补齐单价或金额后再确认，也可以先保存应付。')
  }
  return summary.value.cents === null ? '应付合计整数部分不能超过 20 位。' : ''
}

async function submit(andConfirm = false) {
  if (saving.value) return
  error.value = validateEntry(andConfirm)
  if (error.value) return
  const input = retryInput.value || {
    request_key: key, supplier_id: partyType.value === 'suppliers' ? party.value : null,
    factory_id: partyType.value === 'factories' ? party.value : null, business_date: date.value,
    document_number: number.value.trim(), note: note.value.trim(),
    ...(andConfirm ? { confirm: true } : {}),
    lines: filledLines.value.map((l, i) => ({
      ...l, line_number: i + 1, quantity: decimalText(l.quantity), unit_price: decimalText(l.unit_price) || null, amount: lineAmount(l),
    })),
  }
  saving.value = true; error.value = ''
  try {
    const res = await createManualPayable(input)
    retryInput.value = undefined; creating.value = false; refresh.value++
    open(res.record.id); ElMessage.success(input.confirm ? '手录应付已保存并确认' : '手录应付已保存')
  } catch (e) {
    if (isAxiosError(e) && (!e.response || e.response.status >= 500)) retryInput.value = input
    error.value = showError(e, '保存结果待核实，请以原内容重试。')
  } finally { saving.value = false }
}
async function update(action: 'pricing' | 'confirm') {
  if (!detail.value || saving.value) return
  saving.value = true; error.value = ''
  try {
    const id = detail.value.id
    const res = action === 'confirm' ? await confirmManualPayable(id, etag.value)
      : await priceManualPayable(id, priceLines.value.map(l => ({ ...l, unit_price: l.unit_price || null, amount: l.amount || null })), etag.value)
    applyDocument(res); refresh.value++; ElMessage.success(action === 'confirm' ? '已确认应付' : '已保存核价')
  } catch (e) { error.value = showError(e, '操作失败，请重新读取详情。') }
  finally { saving.value = false }
}
defineExpose({ begin })
const draft = computed(() => detail.value?.status === 'DRAFT')
</script>

<template>
  <div v-if="showList" class="erp-list-data manual-list-panel">
    <div v-if="!hideToolbar" class="erp-list-toolbar manual-list-toolbar">
      <el-input v-model="search" aria-label="查询手录应付" placeholder="往来单位 / 原单号 / 生产任务单号" clearable
        @keyup.enter="applySearch" @clear="applySearch" />
      <el-button @click="applySearch">查询</el-button>
    </div>
    <el-alert v-if="listError" type="error" :closable="false" :title="listError"><el-button link @click="refresh++">重试</el-button></el-alert>
    <div v-loading="loading" class="erp-list-table-frame">
      <el-table :data="list" row-key="id" height="100%" @row-dblclick="(row: ManualPayable) => open(row.id)">
        <template #empty><div v-if="!loading && query">没有匹配的手录应付 <el-button link @click="emit('clearSearch')">清除筛选</el-button></div><span v-else>暂无财务手录应付</span></template>
        <el-table-column label="财务手录单号" min-width="175"><template #default="{ row }"><el-button type="primary" link @click="open(row.id)">{{ row.number }}</el-button></template></el-table-column>
        <el-table-column prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
        <el-table-column prop="business_date" label="收货日期" width="115" />
        <el-table-column prop="document_number" label="原单号" min-width="130" show-overflow-tooltip />
        <el-table-column label="应付金额（元）" align="right" width="130"><template #default="{ row }">{{ row.amount ?? '待核价' }}</template></el-table-column>
        <el-table-column label="已付金额" align="right" width="110"><template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template></el-table-column>
        <el-table-column label="剩余未付" align="right" width="110"><template #default="{ row }">{{ row.remaining_amount ?? (row.amount ?? '—') }}</template></el-table-column>
        <el-table-column label="状态" width="96"><template #default="{ row }">{{ manualStatusLabels[row.payment_status || row.status] || '待确认' }}</template></el-table-column>
      </el-table>
    </div>
    <footer class="erp-list-footer">
      <span>共 {{ total }} 条手录应付</span>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" />
    </footer>
  </div>

  <AppWindowDialog :model-value="creating || !!detailId" :title="creating ? '财务手录应付（表格录入）' : '手录应付详情'"
    :class="{ 'manual-payable-entry': creating }"
    fullscreen edge-to-edge :minimizable="false" :close-on-click-modal="false" @update:model-value="v => { if (!v) close() }">
    <div class="manual-sheet" :class="{ 'manual-sheet--entry': creating }" v-loading="loadingDetail">
      <el-alert v-if="error" type="error" :closable="false" :title="error">
        <el-button v-if="detailId" link :disabled="saving" @click="readVersion++">重新读取</el-button>
        <el-button v-if="creating && !options[partyType].length" link @click="loadOptions">重读档案</el-button>
      </el-alert>

      <template v-if="creating">
        <div class="sheet-header-bar">
          <div class="sheet-field">
            <span class="sheet-label">类型</span>
            <el-radio-group v-model="partyType" aria-label="档案类型" :disabled="disabled" @change="party = ''">
              <el-radio-button value="suppliers">材料商</el-radio-button>
              <el-radio-button value="factories">加工厂</el-radio-button>
            </el-radio-group>
          </div>
          <div class="sheet-field sheet-field--party">
            <span class="sheet-label">往来单位</span>
            <el-select v-model="party" aria-label="往来单位" filterable clearable placeholder="输入名称搜索" :loading="loadingOptions" :disabled="disabled">
              <el-option v-for="o in options[partyType]" :key="o.id" :value="o.id" :label="o.name" />
            </el-select>
          </div>
          <div class="sheet-field sheet-field--date">
            <span class="sheet-label">收货日期</span>
            <el-date-picker v-model="date" type="date" value-format="YYYY-MM-DD" :disabled="disabled" />
          </div>
          <div class="sheet-field sheet-field--doc">
            <span class="sheet-label">送货单号</span>
            <el-input v-model="number" placeholder="原单号（选填）" :disabled="disabled" />
          </div>
          <div class="sheet-field sheet-field--note">
            <span class="sheet-label">备注</span>
            <el-input v-model="note" placeholder="整单备注（选填）" :disabled="disabled" />
          </div>
        </div>

        <div class="excel-grid-wrap">
          <table ref="grid" class="excel-grid" aria-label="手录应付明细">
            <thead>
              <tr>
                <th scope="col" class="col-idx">序号</th>
                <th v-for="col in columns" :key="col.key" scope="col" :class="['col-' + col.key, { 'cell-num': col.numeric }]">
                  {{ col.label }}<span v-if="col.required" class="required"> *</span><span v-if="col.key === 'unit_price' || col.key === 'amount'">（元）</span>
                </th>
                <th scope="col" class="col-op">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(line, i) in lines" :key="i">
                <th scope="row" class="col-idx">{{ i + 1 }}</th>
                <td v-for="(col, j) in columns" :key="col.key" class="entry-cell"
                  :class="{ 'manual-amount': col.key === 'amount' && line.amount?.trim() }"
                  @keydown="navigate($event, i, j)" @paste="pasteCells($event, i, j)">
                  <input v-if="col.key === 'amount'" class="cell-input cell-num" inputmode="decimal" autocomplete="off"
                    aria-label="原单金额" :title="line.amount?.trim() ? '手填金额优先，清空后恢复自动计算' : '按数量和单价自动计算，可手动修改'" :disabled="disabled"
                    :value="line.amount ?? lineAmount(line)" @input="line.amount = ($event.target as HTMLInputElement).value"
                    @blur="!line.amount?.trim() && (line.amount = null)" />
                  <input v-else v-model="line[col.key]" class="cell-input" :class="{ 'cell-num': col.numeric }"
                    :aria-label="col.label" :aria-required="col.required" :inputmode="col.numeric ? 'decimal' : 'text'"
                    :placeholder="i === 0 ? col.placeholder : undefined" :disabled="disabled" autocomplete="off" />
                </td>
                <td class="col-op">
                  <button type="button" class="row-del-btn" :aria-label="`删除第${i + 1}行`" title="删除此行"
                    :disabled="disabled || lines.length === 1" @click="lines.splice(i, 1)">×</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <template v-if="detail">
        <div class="sheet-header-bar">
          <strong>{{ detail.party_name }}</strong>
          <span>单号：{{ detail.number }}</span>
          <span>收货：{{ detail.business_date }}</span>
          <span>原单：{{ detail.document_number || '—' }}</span>
          <span>状态：{{ manualStatusLabels[detail.payment_status || detail.status] || '待确认' }}</span>
          <span>应付：<strong>{{ detail.amount ?? '待核价' }}</strong></span>
          <span>已付：{{ detail.paid_amount ?? '0.00' }}</span>
          <span>剩余：{{ detail.remaining_amount ?? (detail.amount ?? '—') }}</span>
          <span>到期：{{ detail.due_month?.slice(0, 7) || '—' }}</span>
          <span>经办：{{ detail.recorded_by_name }}</span>
          <span v-if="detail.confirmed_by_name">确认：{{ detail.confirmed_by_name }}</span>
        </div>
        <p v-if="detail.note" class="detail-note">备注：{{ detail.note }}</p>
        <el-table :data="detail.lines" row-key="id" border>
          <el-table-column prop="task_number" label="生产任务单号" min-width="125" />
          <el-table-column prop="item_name" label="品名" min-width="120" />
          <el-table-column prop="specification" label="规格" min-width="120" />
          <el-table-column prop="quantity" label="数量" align="right" width="110" />
          <el-table-column prop="unit" label="单位" width="80" />
          <el-table-column label="单价" min-width="115">
            <template #default="{ row, $index }">
              <el-input v-if="draft && allowed('change') && priceLines[$index]" v-model="priceLines[$index]!.unit_price" :disabled="saving" inputmode="decimal" aria-label="核定单价" @input="priceDirty = true; priceLines[$index]!.amount = null" />
              <span v-else>{{ row.unit_price ?? '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="金额（元）" min-width="125">
            <template #default="{ row, $index }">
              <el-input v-if="draft && allowed('change') && priceLines[$index]" v-model="priceLines[$index]!.amount" :disabled="saving" inputmode="decimal" aria-label="核定金额" @input="priceDirty = true" />
              <span v-else>{{ row.amount ?? '—' }}</span>
            </template>
          </el-table-column>
        </el-table>
        <h3 class="recon-heading">仓库收货核对</h3>
        <PayableReconciliation :id="detail.id" source="manual" @changed="readVersion++; refresh++" />
      </template>
    </div>
    <template #footer>
      <div v-if="creating" class="sheet-summary-bar">
        <div class="sheet-add-actions">
          <el-button link type="primary" :disabled="disabled" @click="addRows(1)">+ 添加一行</el-button>
          <el-button link type="primary" :disabled="disabled" @click="addRows(5)">+ 批量加 5 行</el-button>
        </div>
        <span class="sheet-hint">可粘贴 Excel 多行数据　Tab 横移 · Enter 换行</span>
        <div class="sheet-total-display" aria-live="polite">
          <span>已填 {{ filledLines.length }} 行</span>
          <span v-if="summary.pending" class="pending-count">{{ summary.pending }} 行待核价</span>
          <span>{{ summary.pending ? '已填金额小计' : '合计金额' }}</span>
          <strong v-if="summary.cents !== null">¥ {{ ledgerMoney(moneyText(summary.cents)) }}</strong>
          <strong v-else class="pending-count">请核对金额</strong>
        </div>
      </div>
      <el-button :disabled="saving" @click="close">关闭</el-button>
      <el-button v-if="creating" :loading="saving" @click="submit(false)">{{ retryInput ? '按原内容重试' : '保存应付' }}</el-button>
      <el-button v-if="creating && allowed('confirm') && !retryInput" type="primary" :loading="saving" @click="submit(true)">保存并确认应付</el-button>
      <el-button v-if="draft && allowed('change')" :disabled="!priceDirty" :loading="saving" @click="update('pricing')">保存核价</el-button>
      <el-button v-if="draft && allowed('confirm')" type="primary" :disabled="priceDirty || detail?.amount == null" :loading="saving" @click="update('confirm')">确认应付</el-button>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.manual-list-toolbar { gap: 8px; }
.manual-list-toolbar > .el-input { flex: 0 0 280px; width: 280px; }
.manual-sheet {
  display: flex; flex-direction: column; gap: 12px; padding: 14px 20px 18px;
  box-sizing: border-box; background: var(--erp-color-page); min-height: 100%;
}
.sheet-header-bar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px;
  padding: 12px 16px; border: 1px solid var(--erp-color-border); border-radius: 6px; background: var(--erp-color-surface);
}
/* 仅在新建手录单时接管弹窗布局，表格单独滚动。 */
:global(.app-window-dialog.manual-payable-entry.is-maximized) {
  height: 100dvh !important; width: 100% !important; border: 0; border-radius: 0;
}
:global(.app-window-dialog.manual-payable-entry > .app-window-dialog__body) {
  display: flex; padding: 0; overflow: hidden;
}
:global(.el-dialog.app-window-dialog.manual-payable-entry > .el-dialog__footer.app-window-dialog__footer) {
  display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; row-gap: 6px;
  padding: 6px 12px max(8px, env(safe-area-inset-bottom)) !important;
  border-top: 1px solid var(--erp-color-border); background: var(--erp-color-surface);
}
.manual-sheet--entry {
  flex: 1; min-width: 0; min-height: 0; gap: 0; padding: 0; background: var(--erp-color-surface);
}
.manual-sheet--entry > .el-alert { flex: none; max-height: 22%; overflow: auto; }
.manual-sheet--entry .sheet-header-bar {
  flex: none; gap: 6px 14px; padding: 7px 12px; border: 0; border-radius: 0;
  max-height: 45%; overflow: auto; background: var(--erp-color-surface);
}
.sheet-field { display: flex; align-items: center; gap: 6px; }
.sheet-label { font-size: 13px; font-weight: 500; color: var(--erp-color-text-primary); white-space: nowrap; }
.sheet-field--party { flex: 1 1 300px; min-width: 245px; }
.sheet-field--party .el-select { flex: 1; min-width: 0; }
.sheet-field--date :deep(.el-date-editor) { width: 148px; }
.sheet-field--doc .el-input { width: 165px; }
.sheet-field--note { flex: 1 1 200px; min-width: 160px; }
.sheet-field--note .el-input { flex: 1; }

.excel-grid-wrap {
  --grid-header-height: 34px;
  --grid-row-height: 32px;
  --grid-border: var(--erp-color-border);
  flex: 1; min-height: 0; overflow: auto; scroll-padding-top: var(--grid-header-height);
  border-top: 1px solid var(--grid-border);
}
.excel-grid {
  width: 100%; min-width: 940px; border-spacing: 0; border-collapse: separate;
  table-layout: fixed; font-size: 13px; font-variant-numeric: tabular-nums; background: var(--erp-color-surface);
}
.excel-grid th, .excel-grid td {
  box-sizing: border-box; height: var(--grid-row-height); padding: 0; background: var(--erp-color-surface);
  border: 0; border-right: 1px solid var(--grid-border); border-bottom: 1px solid var(--grid-border);
}
.excel-grid tr > :last-child { border-right: 0; }
.excel-grid thead th {
  position: sticky; top: 0; z-index: 1; height: var(--grid-header-height); padding: 0 8px; white-space: nowrap;
  text-align: left; font-weight: 600; background: var(--erp-table-header-background); color: var(--erp-table-header-text);
}
.excel-grid .required { color: var(--erp-color-danger); }
.excel-grid .col-idx, .excel-grid .col-op { width: 48px; text-align: center; }
.excel-grid .col-task_number { width: 15%; }
.excel-grid .col-specification { width: 18%; }
.excel-grid .col-quantity { width: 10%; }
.excel-grid .col-unit { width: 8%; }
.excel-grid .col-unit_price { width: 12%; }
.excel-grid .col-amount { width: 14%; }
.excel-grid .cell-num { text-align: right; font-variant-numeric: tabular-nums; }
.excel-grid tbody .col-idx {
  font-size: 12px; font-weight: 500; color: var(--erp-color-text-secondary); background: var(--erp-table-background);
}
.excel-grid tbody tr:focus-within .col-idx {
  color: var(--erp-color-brand); background: var(--erp-table-header-background); font-weight: 700;
}
.excel-grid .entry-cell { position: relative; }
.excel-grid .manual-amount::before {
  content: ''; position: absolute; top: 0; left: 0; pointer-events: none;
  border-top: 7px solid var(--erp-color-focus); border-right: 7px solid transparent;
}
.excel-grid .entry-cell:focus-within::after {
  content: ''; position: absolute; inset: 0; border: 2px solid var(--erp-color-focus); pointer-events: none;
}
/* 取消全局弹窗原生控件样式，边线和焦点只由单元格绘制。 */
.manual-sheet--entry .excel-grid tbody .entry-cell > input.cell-input {
  display: block; box-sizing: border-box; width: 100%; margin: 0;
  height: calc(var(--grid-row-height) - 1px) !important; min-height: 0 !important; padding: 0 8px !important;
  appearance: none; border: 0 !important; border-radius: 0 !important;
  outline: none !important; box-shadow: none !important; background: var(--erp-color-surface) !important;
  font: inherit; font-size: inherit !important; color: var(--erp-color-text-primary) !important; caret-color: var(--erp-color-focus);
}
.excel-grid .row-del-btn {
  border: 0; background: transparent; color: var(--erp-color-text-muted); font-size: 16px; line-height: 1;
  cursor: pointer; width: 28px; height: 28px; border-radius: 4px;
}
.row-del-btn:hover:not(:disabled) { color: var(--erp-color-danger); background: var(--erp-color-danger-soft); }
.row-del-btn:disabled { opacity: 0.35; cursor: not-allowed; }
.sheet-summary-bar, .sheet-add-actions, .sheet-total-display { display: flex; align-items: center; }
.sheet-summary-bar {
  flex: 1 1 auto; flex-wrap: wrap; gap: 4px 16px; margin-right: 16px; text-align: left;
  font-size: 13px; color: var(--erp-color-text-secondary);
}
.sheet-hint { font-size: 12px; }
.sheet-total-display { flex-wrap: wrap; gap: 4px 10px; margin-left: auto; font-variant-numeric: tabular-nums; }
.sheet-total-display strong { font-size: 17px; color: var(--erp-color-brand); }
.sheet-total-display .pending-count { color: var(--erp-color-warning); }
@media (max-width: 1180px) {
  .sheet-hint { display: none; }
}
@media (max-width: 900px) {
  .sheet-summary-bar { flex-basis: 100%; margin: 0; }
}
@media (max-width: 480px) {
  :global(.el-dialog.app-window-dialog.manual-payable-entry > .el-dialog__footer.app-window-dialog__footer) { padding-inline: 8px !important; }
  :global(.manual-payable-entry .app-window-dialog__footer > .el-button) { padding-inline: 9px; }
  .sheet-field { flex: 1 1 100%; min-width: 0; }
  .sheet-label { min-width: 54px; }
}
.detail-note { margin: 0; font-size: 13px; color: var(--erp-color-text-secondary); }
.recon-heading { margin: 4px 0 0; font-size: 15px; }
</style>
