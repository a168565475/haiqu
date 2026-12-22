<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { listHistoricalPayables } from '@/api/financeHistoricalPayables'
import type { HistoricalPayableList } from '@/types/financeHistoricalPayables'
import { useAuthStore } from '@/stores/auth'
import { ledgerMoney, ledgerRequestError } from './supplierLedgerDisplay'

const props = defineProps<{ factoriesOnly?: boolean; externalQuery?: string; hideToolbar?: boolean }>()
const emit = defineEmits<{ clearSearch: [] }>()
const router = useRouter()
const auth = useAuthStore()
const result = shallowRef<HistoricalPayableList>()
const loading = ref(false)
const error = ref('')
const page = ref(1)
const search = ref('')
const appliedSearch = ref(props.externalQuery?.trim() ?? '')
const refresh = ref(0)
const priceBasisLabels = { O: '逐行计价', AA: '整单计价' }
const countFormat = new Intl.NumberFormat('zh-CN')

watch(() => props.externalQuery, val => {
  if (val !== undefined) {
    appliedSearch.value = val.trim()
    page.value = 1
    refresh.value++
  }
})
function applySearch() {
  appliedSearch.value = search.value.trim()
  page.value = 1
  refresh.value++
}

function sourceAmount(value: string) {
  return ledgerMoney(value.replace(/(\.\d{2}\d*?)0+$/, '$1'))
}

watch([page, appliedSearch, refresh], async ([p, q], _, cleanup) => {
  const request = new AbortController()
  cleanup(() => request.abort())
  loading.value = true
  error.value = ''
  result.value = undefined
  try {
    const response = await listHistoricalPayables(p, q, request.signal, props.factoriesOnly)
    if (!request.signal.aborted) result.value = response
  } catch (cause) {
    if (!request.signal.aborted) error.value = ledgerRequestError(cause, '历史货款加载失败。')
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <section class="erp-list-data history-sheet" :aria-label="factoriesOnly ? '外发应付历史货款' : '采购应付历史货款'">
    <header class="history-heading">
      <div class="history-title">
        <h2>{{ factoriesOnly ? '加工厂历史货款' : '历史货款' }}</h2>
        <span v-if="result" class="history-count">{{ countFormat.format(result.meta.party_count) }} 家往来单位 · {{ countFormat.format(result.meta.total) }} 行</span>
      </div>
      <nav class="history-nav" aria-label="历史货款相关页面">
        <el-button v-if="auth.user?.is_superuser || auth.hasPermission('finance.view_supplierledger')" link type="primary"
          @click="router.push({name: 'finance-supplier-ledger'})">查看原表期末余额</el-button>
      </nav>
    </header>
    <div class="history-toolbar">
      <form v-if="!hideToolbar" class="erp-list-filters history-search" role="search" @submit.prevent="applySearch">
        <el-input v-model="search" aria-label="查询历史货款" placeholder="往来单位、生产任务单号或原单号" :prefix-icon="Search" :maxlength="200" clearable @clear="applySearch" />
        <el-button type="primary" native-type="submit">查询</el-button>
      </form>
      <div class="history-total" aria-live="polite">
        <span>{{ appliedSearch ? '查询合计（元）' : '历史货款合计（元）' }}</span>
        <strong>{{ result ? ledgerMoney(result.meta.amount_total) : '—' }}</strong>
      </div>
    </div>
    <el-alert v-if="error" type="error" :closable="false" :title="error"><el-button link @click="refresh++">重试</el-button></el-alert>
    <div v-else v-loading="loading" class="erp-list-table-frame">
      <el-table :data="result?.data ?? []" row-key="id" height="100%">
        <template #empty><div v-if="!loading && appliedSearch">没有匹配的历史货款 <el-button link @click="emit('clearSearch')">清除筛选</el-button></div><span v-else>{{ loading ? '正在加载历史货款…' : '暂无历史货款' }}</span></template>
        <el-table-column prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
        <el-table-column prop="task_number" label="生产任务单号" min-width="135" show-overflow-tooltip />
        <el-table-column prop="business_date" label="收货日期" width="115" />
        <el-table-column label="历史货款（元）" min-width="150" align="right" show-overflow-tooltip><template #default="{ row }"><span class="history-amount">{{ sourceAmount(row.amount) }}</span></template></el-table-column>
        <el-table-column prop="document_number" label="原单号" min-width="110" show-overflow-tooltip />
        <el-table-column prop="item_name" label="品名" min-width="110" show-overflow-tooltip />
        <el-table-column prop="specification" label="规格" min-width="130" show-overflow-tooltip />
        <el-table-column prop="quantity" label="原表数量" width="100" align="right" show-overflow-tooltip />
        <el-table-column prop="unit_price" label="原表单价" width="115" align="right" show-overflow-tooltip />
        <el-table-column label="计价依据" width="110"><template #default="{ row }">{{ row.price_basis ? priceBasisLabels[row.price_basis as keyof typeof priceBasisLabels] : '—' }}</template></el-table-column>
        <el-table-column prop="source_row" label="原表行" width="85" align="right" />
      </el-table>
    </div>
    <footer v-if="result && result.meta.total > result.meta.page_size" class="erp-list-footer">
      <el-pagination v-model:current-page="page" :page-size="result.meta.page_size" :total="result.meta.total" :pager-count="5" layout="prev, pager, next" />
    </footer>
  </section>
</template>

<style scoped>
.history-heading, .history-toolbar, .history-title, .history-nav, .history-total {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.history-heading, .history-toolbar {
  justify-content: space-between;
  gap: 8px 20px;
  margin-bottom: 12px;
}
.history-title { gap: 4px 14px; }
.history-title h2 {
  margin: 0;
  color: var(--erp-color-text-primary);
  font-family: var(--erp-font-body);
  font-weight: 650;
  font-size: 22px;
  line-height: 30px;
}
.history-count, .history-total { font-size: 13px; color: var(--erp-color-text-secondary); }
.history-nav { gap: 4px 16px; }
.history-nav .el-button { margin: 0; min-height: 32px; }
.history-sheet .history-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: min(100%, 380px);
}
.history-total { gap: 6px; }
.history-total strong { font-size: 19px; line-height: 26px; color: var(--erp-color-text-primary); }
.history-total strong, .history-amount { font-variant-numeric: tabular-nums; }
.history-amount { font-weight: 600; }
</style>
