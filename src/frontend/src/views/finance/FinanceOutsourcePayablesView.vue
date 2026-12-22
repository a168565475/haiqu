<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { fetchOutsourcePayables } from '@/api/financeOutsourcePayables'
import { compactDecimal } from '@/utils/compactDecimal'
import { outsourcePayableSources, outsourcePayableStatuses } from '@/types/financeOutsourcePayables'
import type { OutsourcePayable, OutsourcePayableQuery, OutsourcePayableSource, OutsourcePayableStatus } from '@/types/financeOutsourcePayables'
import HistoricalPayablesPanel from './HistoricalPayablesPanel.vue'
import ManualPayablesPanel from './ManualPayablesPanel.vue'
import OpeningAndAdjustmentsPanel from './OpeningAndAdjustmentsPanel.vue'
import OutsourcePayableDetail from './OutsourcePayableDetail.vue'
import PayableAdjustmentDialog from './PayableAdjustmentDialog.vue'

type SourceTab = 'business' | 'manual' | 'opening' | 'historical'

const allStatusTabs: OutsourcePayableStatus[] = [
  'WAITING_PRICE', 'WAITING_FINANCE_CONFIRM', 'WAITING_PAYMENT', 'PARTIALLY_PAID', 'PAID', 'VOID',
]

const auth = useAuthStore()
const canView = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.view_outsourcepayable'))
const canAddManual = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.add_purchasepayable'))
const status = ref<OutsourcePayableStatus>('WAITING_PRICE')
const statusCounts = ref<Partial<Record<OutsourcePayableStatus, number>>>({})
const page = ref(1)
const search = ref('')
const month = ref('')
const source = ref<OutsourcePayableSource | ''>('')
const applied = reactive<Pick<OutsourcePayableQuery, 'q' | 'month' | 'source_kind'>>({})
const hasFilters = computed(() => !!(search.value.trim() || month.value || source.value))
const rows = ref<OutsourcePayable[]>([])
const total = ref(0)
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const route = useRoute()
const router = useRouter()
const manualPanel = ref<InstanceType<typeof ManualPayablesPanel>>()
const openingPanel = ref<InstanceType<typeof OpeningAndAdjustmentsPanel>>()
const adjustmentOpen = ref(false)
const manualSearchDraft = ref('')
const manualSearchApplied = ref('')
const openingSearchDraft = ref('')
const openingSearchApplied = ref('')
const openingSubTab = ref<'opening' | 'adjustment'>('opening')
const historicalSearchDraft = ref('')
const historicalSearchApplied = ref('')
const detailId = computed(() => typeof route.query.payable_id === 'string' ? route.query.payable_id : '')
const sourceTab = ref<SourceTab>(route.query.source === 'opening' ? 'opening' : 'business')

function openDetail(id?: string) {
  void router.replace({ query: { ...route.query, payable_id: id } })
}
let listVersion = 0

async function load() {
  const version = ++listVersion
  error.value = ''
  loading.value = true
  try {
    const result = await fetchOutsourcePayables({ ...applied, status: status.value, page: page.value, page_size: 20 })
    if (version !== listVersion) return
    rows.value = result.data
    total.value = result.meta.total
    if (result.status_counts) {
      statusCounts.value = result.status_counts as Partial<Record<OutsourcePayableStatus, number>>
    }
    loaded.value = true
  } catch (cause) {
    if (version !== listVersion) return
    loaded.value = false
    rows.value = []
    error.value = axios.isAxiosError(cause) && cause.response?.data?.error?.message || '外发应付加载失败，请重试。'
  } finally {
    if (version === listVersion) loading.value = false
  }
}
function filter(reset = false) {
  if (reset) { search.value = ''; month.value = ''; source.value = '' }
  Object.assign(applied, { q: search.value.trim() || undefined, month: month.value || undefined, source_kind: source.value || undefined })
  page.value = 1
  void load()
}
function selectStatus(next: OutsourcePayableStatus) {
  status.value = next
  page.value = 1
  void load()
}
watch(canView, allowed => {
  if (allowed) void load()
  else { ++listVersion; rows.value = []; loaded.value = false; loading.value = false }
}, { immediate: true })
</script>

<template>
  <section class="erp-glass-list outsource-payables">
    <el-alert v-if="!canView" title="没有外发应付查看权限，请联系授权管理员。" type="warning" :closable="false" />
    <template v-else>
      <div class="erp-list-filter">
        <div class="erp-list-heading outsource-heading">
          <div class="erp-list-title-row">
            <h1>外发应付</h1>
          </div>
          <nav class="payable-underline-tabs" aria-label="外发应付来源">
            <button type="button" :class="{ active: sourceTab === 'business' }" :aria-pressed="sourceTab === 'business'" @click="sourceTab = 'business'">外发业务单</button>
            <button type="button" :class="{ active: sourceTab === 'manual' }" :aria-pressed="sourceTab === 'manual'" @click="sourceTab = 'manual'">手录记录</button>
            <button type="button" :class="{ active: sourceTab === 'opening' }" :aria-pressed="sourceTab === 'opening'" @click="sourceTab = 'opening'">期初与调账</button>
            <button type="button" :class="{ active: sourceTab === 'historical' }" :aria-pressed="sourceTab === 'historical'" @click="sourceTab = 'historical'">历史货款</button>
          </nav>
          <div v-if="canAddManual" class="outsource-quick-btns">
            <el-button @click="adjustmentOpen = true">记调账/扣款</el-button>
            <el-button type="primary" @click="manualPanel?.begin()">财务手录</el-button>
          </div>
        </div>
        <div v-if="sourceTab === 'business'" class="erp-list-filters clean-filters">
          <el-input v-model="search" aria-label="搜索外发应付" placeholder="生产任务单号 / 加工厂 / 单号" clearable
            @keyup.enter="filter()" @clear="filter()" />
          <el-select v-model="source" aria-label="应付来源" placeholder="全部来源" clearable @change="filter()">
            <el-option v-for="(label, key) in outsourcePayableSources" :key="key" :label="label" :value="key" />
          </el-select>
          <el-date-picker v-model="month" aria-label="归属月份" type="month" placeholder="归属月份" value-format="YYYY-MM"
            clearable @change="filter()" />
          <el-button v-if="hasFilters" link type="info" @click="filter(true)">重置</el-button>
        </div>
        <div v-else-if="sourceTab === 'manual'" class="erp-list-filters clean-filters">
          <el-input v-model="manualSearchDraft" aria-label="查询手录应付" placeholder="加工厂 / 原单号 / 生产任务单号" clearable
            @keyup.enter="manualSearchApplied = manualSearchDraft" @clear="manualSearchApplied = ''" />
          <el-button v-if="manualSearchDraft || manualSearchApplied" link type="info" @click="manualSearchDraft = ''; manualSearchApplied = ''">重置</el-button>
        </div>
        <div v-else-if="sourceTab === 'opening'" class="erp-list-filters clean-filters">
          <el-select v-model="openingSubTab" aria-label="期初或调账类型">
            <el-option value="opening" label="期初欠款 / 预付" />
            <el-option value="adjustment" label="月结调账 / 扣款" />
          </el-select>
          <el-input v-model="openingSearchDraft" aria-label="查询期初与调账" placeholder="加工厂 / 单号 / 原因" clearable
            @keyup.enter="openingSearchApplied = openingSearchDraft" @clear="openingSearchApplied = ''" />
          <el-button v-if="openingSearchDraft || openingSearchApplied" link type="info" @click="openingSearchDraft = ''; openingSearchApplied = ''">重置</el-button>
        </div>
        <form v-else-if="sourceTab === 'historical'" class="erp-list-filters clean-filters" role="search"
          @submit.prevent="historicalSearchApplied = historicalSearchDraft">
          <el-input v-model="historicalSearchDraft" aria-label="查询历史货款" placeholder="加工厂、生产任务单号或原单号" clearable
            @clear="historicalSearchApplied = ''" />
          <el-button v-if="historicalSearchDraft || historicalSearchApplied" link type="info" @click="historicalSearchDraft = ''; historicalSearchApplied = ''">重置</el-button>
        </form>
      </div>

      <HistoricalPayablesPanel v-if="sourceTab === 'historical'" factories-only :external-query="historicalSearchApplied" hide-toolbar />
      <OpeningAndAdjustmentsPanel v-else-if="sourceTab === 'opening'" ref="openingPanel" party-type="FACTORY"
        :external-query="openingSearchApplied" :external-sub-tab="openingSubTab" />
      <ManualPayablesPanel ref="manualPanel" :show-list="sourceTab === 'manual'" default-party-type="factories"
        filter-party-type="FACTORY" :external-query="manualSearchApplied" hide-toolbar />

      <div v-if="sourceTab === 'business'" class="erp-list-data">
        <div class="erp-list-toolbar outsource-status-toolbar">
          <nav class="erp-list-tabs status-tabs" aria-label="应付状态">
            <button v-for="key in allStatusTabs" :key="key" type="button"
              :class="{ active: status === key }" :aria-pressed="status === key" @click="selectStatus(key)">
              <span>{{ outsourcePayableStatuses[key] }}</span>
              <span v-if="(statusCounts[key] ?? 0) > 0" class="tab-corner-badge">{{ statusCounts[key] }}</span>
            </button>
          </nav>
          <el-button :loading="loading" @click="load">刷新</el-button>
        </div>
        <el-alert v-if="error" type="error" :closable="false" :title="error"><el-button link @click="load">重试</el-button></el-alert>
        <div v-loading="loading" class="erp-list-table-frame" :aria-busy="loading">
          <el-table :data="rows" row-key="id" height="100%">
            <el-table-column prop="production_task_number" label="生产任务单号" width="135" show-overflow-tooltip />
            <el-table-column prop="factory_name" label="加工厂" min-width="135" show-overflow-tooltip>
              <template #default="{ row }">{{ row.factory_name || '待核对' }}</template>
            </el-table-column>
            <el-table-column prop="craft_name" label="工序" width="95" show-overflow-tooltip />
            <el-table-column prop="part_name" label="部件" min-width="130" show-overflow-tooltip />
            <el-table-column label="来源" width="98"><template #default="{ row }">{{ outsourcePayableSources[row.source_kind as OutsourcePayableSource] }}</template></el-table-column>
            <el-table-column prop="business_month" label="归属月份" width="100" />
            <el-table-column label="来源量 / 调整量" width="128" align="right"><template #default="{ row }">{{ compactDecimal(row.quantity) }} {{ row.unit }}</template></el-table-column>
            <el-table-column label="参考单价" width="96" align="right"><template #default="{ row }">{{ compactDecimal(row.reference_unit_price) }}</template></el-table-column>
            <el-table-column label="核定单价" width="96" align="right"><template #default="{ row }">{{ compactDecimal(row.unit_price) }}</template></el-table-column>
            <el-table-column label="应付金额" width="110" align="right"><template #default="{ row }">{{ row.amount ?? '—' }}</template></el-table-column>
            <el-table-column label="已付金额" width="100" align="right"><template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template></el-table-column>
            <el-table-column label="剩余未付" width="100" align="right"><template #default="{ row }">{{ row.remaining_amount ?? (row.amount ?? '—') }}</template></el-table-column>
            <el-table-column label="状态" width="104"><template #default="{ row }">{{ outsourcePayableStatuses[(row.payment_status || row.status) as OutsourcePayableStatus] }}</template></el-table-column>
            <el-table-column prop="order_number" label="外发单号" min-width="140" show-overflow-tooltip />
            <el-table-column label="操作" width="86" fixed="right" align="center"><template #default="{ row }">
              <el-button link type="primary" :aria-label="row.number + ' 查看明细'" @click="openDetail(row.id)">查看明细</el-button>
            </template></el-table-column>
            <template #empty>
              <span v-if="loading || error">{{ loading ? '正在加载外发应付…' : '外发应付尚未成功加载' }}</span>
              <span v-else>暂无符合条件的外发业务单 <el-button link type="primary" @click="sourceTab = 'historical'">查看加工厂历史货款</el-button></span>
            </template>
          </el-table>
        </div>
        <div v-if="loaded" class="erp-list-footer"><span>共 {{ total }} 条计价明细</span><el-pagination v-model:current-page="page"
          :page-size="20" :total="total" layout="prev, pager, next" :disabled="loading" @current-change="load" /></div>
      </div>
    </template>
    <OutsourcePayableDetail v-if="canView && detailId" :key="detailId" :id="detailId" @close="openDetail()" @updated="load"
      @open-record="openDetail" />
    <PayableAdjustmentDialog :visible="adjustmentOpen" default-party-type="FACTORY" @close="adjustmentOpen = false"
      @saved="openingPanel?.reload()" />
  </section>
</template>

<style scoped>
.outsource-payables .outsource-heading { display: flex; align-items: center; flex-wrap: wrap; height: auto; gap: 8px 24px; }
.outsource-payables .outsource-heading:only-child { margin-bottom: 0; }
.payable-underline-tabs { display: flex; align-items: center; gap: 20px; }
.payable-underline-tabs button {
  position: relative; padding: 6px 2px; border: 0; background: transparent; cursor: pointer;
  font-size: 14px; font-weight: 500; color: var(--erp-color-text-secondary, #5c6670); transition: color .15s;
}
.payable-underline-tabs button:hover { color: var(--erp-color-text-primary, #1f2937); }
.payable-underline-tabs button.active { color: var(--erp-color-brand, #2563eb); font-weight: 600; }
.payable-underline-tabs button.active::after {
  content: ''; position: absolute; left: 0; right: 0; bottom: -2px; height: 2px;
  border-radius: 2px; background: var(--erp-color-brand, #2563eb);
}
.outsource-quick-btns { margin-left: auto; display: flex; align-items: center; gap: 8px; }
.clean-filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.clean-filters > .el-input { flex: 0 0 240px; width: 240px; }
.clean-filters > .el-select { flex: 0 0 136px; width: 136px; }
.clean-filters :deep(.el-date-editor) { flex: 0 0 146px !important; width: 146px !important; max-width: 146px !important; }
.outsource-payables .outsource-status-toolbar { justify-content: space-between; align-items: center; overflow: visible !important; padding-top: 8px; }
.status-tabs { overflow: visible !important; padding: 4px 4px 0 0; }
.status-tabs button { position: relative; overflow: visible !important; }
.tab-corner-badge {
  position: absolute; top: -7px; right: -7px; z-index: 2; min-width: 18px; height: 18px; padding: 0 5px;
  border-radius: 999px; background: var(--erp-color-danger, #e5484d); color: #fff;
  font-size: 11px; line-height: 18px; text-align: center; font-weight: 600; pointer-events: none;
}
</style>
