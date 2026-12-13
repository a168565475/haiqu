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
import OutsourcePayableDetail from './OutsourcePayableDetail.vue'

const auth = useAuthStore()
const canView = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.view_outsourcepayable'))
const history = ref(false)
const status = ref<OutsourcePayableStatus>('WAITING_PRICE')
const page = ref(1)
const search = ref('')
const month = ref('')
const source = ref<OutsourcePayableSource | ''>('')
const applied = reactive<Pick<OutsourcePayableQuery, 'q' | 'month' | 'source_kind'>>({})
const rows = ref<OutsourcePayable[]>([])
const total = ref(0)
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const route = useRoute()
const router = useRouter()
const detailId = computed(() => typeof route.query.payable_id === 'string' ? route.query.payable_id : '')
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
        <div class="erp-list-heading outsource-heading"><div class="erp-list-title-row">
          <h1>外发应付</h1><span v-if="loaded && !history" class="erp-list-count">{{ total }} 条计价明细</span>
        </div>
          <nav class="erp-list-tabs" aria-label="外发应付来源">
            <button type="button" :class="{active: !history}" :aria-pressed="!history" @click="history = false">外发业务单</button>
            <button type="button" :class="{active: history}" :aria-pressed="history" @click="history = true">历史货款</button>
          </nav>
        </div>
        <div v-if="!history" class="erp-list-filters">
          <el-input v-model="search" aria-label="搜索外发应付" placeholder="生产任务单号 / 加工厂 / 单号" clearable @keyup.enter="filter()" />
          <label>来源<el-select v-model="source" aria-label="应付来源" placeholder="全部来源" clearable>
            <el-option v-for="(label, key) in outsourcePayableSources" :key="key" :label="label" :value="key" />
          </el-select></label>
          <label>归属月份<el-date-picker v-model="month" aria-label="归属月份" type="month" placeholder="全部月份" value-format="YYYY-MM" /></label>
          <div class="erp-list-filter-actions"><el-button @click="filter(true)">重置</el-button><el-button type="primary" @click="filter()">应用筛选</el-button></div>
        </div>
      </div>
      <HistoricalPayablesPanel v-if="history" factories-only />
      <div v-else class="erp-list-data">
        <div class="erp-list-toolbar">
          <nav class="erp-list-tabs" aria-label="应付状态">
            <button v-for="(label, key) in outsourcePayableStatuses" :key="key" type="button" :class="{ active: status === key }"
              :aria-pressed="status === key" @click="selectStatus(key)">{{ label }}</button>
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
            <el-table-column prop="business_month" label="归属月份" width="105" />
            <el-table-column label="来源量 / 调整量" width="135" align="right"><template #default="{ row }">{{ compactDecimal(row.quantity) }} {{ row.unit }}</template></el-table-column>
            <el-table-column label="参考单价" width="110" align="right"><template #default="{ row }">{{ compactDecimal(row.reference_unit_price) }}</template></el-table-column>
            <el-table-column label="核定单价" width="110" align="right"><template #default="{ row }">{{ compactDecimal(row.unit_price) }}</template></el-table-column>
            <el-table-column label="计价单位" width="90"><template #default="{ row }">元/{{ row.price_unit === 'SQUARE_METER' ? '㎡' : row.unit }}</template></el-table-column>
            <el-table-column label="应付金额（元）" width="128" align="right"><template #default="{ row }">{{ row.amount ?? '—' }}</template></el-table-column>
            <el-table-column label="状态" width="115"><template #default="{ row }">{{ outsourcePayableStatuses[row.status as OutsourcePayableStatus] }}</template></el-table-column>
            <el-table-column prop="order_number" label="外发单号" min-width="150" show-overflow-tooltip />
            <el-table-column prop="source_number" label="来源单号" min-width="150" show-overflow-tooltip />
            <el-table-column label="操作" width="86" fixed="right" align="center"><template #default="{ row }">
              <el-button link type="primary" :aria-label="row.number + ' 查看明细'" @click="openDetail(row.id)">查看明细</el-button>
            </template></el-table-column>
            <template #empty>
              <span v-if="loading || error">{{ loading ? '正在加载外发应付…' : '外发应付尚未成功加载' }}</span>
              <span v-else>暂无符合条件的外发业务单 <el-button link type="primary" @click="history = true">查看加工厂历史货款</el-button></span>
            </template>
          </el-table>
        </div>
        <div v-if="loaded" class="erp-list-footer"><span>共 {{ total }} 条计价明细</span><el-pagination v-model:current-page="page"
          :page-size="20" :total="total" layout="prev, pager, next" :disabled="loading" @current-change="load" /></div>
      </div>
    </template>
    <OutsourcePayableDetail v-if="canView && detailId" :key="detailId" :id="detailId" @close="openDetail()" @updated="load"
      @open-record="openDetail" />
  </section>
</template>

<style scoped>
.outsource-payables .outsource-heading { flex-wrap: wrap; height: auto; }
.outsource-payables .outsource-heading:only-child { margin-bottom: 0; }
.outsource-payables .erp-list-filters > .el-input { width: 260px; }
.outsource-payables .erp-list-filters .el-select { width: 132px; }
.outsource-payables .erp-list-filters :deep(.el-date-editor) { width: 146px; }
.outsource-payables .erp-list-toolbar { justify-content: space-between; }
</style>
