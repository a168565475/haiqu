<script setup lang="ts">
import ActionSelectButton from '@/components/common/ActionSelectButton.vue'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchPurchaseReceiptRecord, fetchPurchaseReceiptRecords } from '@/api/inventory'
import { fetchOutsourcingQualityReceipts } from '@/api/outsourcingQuality'
import { qualitySourcePermissions } from '@/config/sidebarMenu'
import { canOpenMenu } from '@/router/pageAccess'
import { useAuthStore } from '@/stores/auth'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue'
import OutsourcingQualityDialog from '@/components/outsourcing/OutsourcingQualityDialog.vue'
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { formatInboundProductField, formatTime } from '@/views/procurement/purchaseOrderDetailDisplay'
import type { PurchaseReceiptRecord, PurchaseReceiptRecordsPage, PurchaseReceiptStatus } from '@/types/inventory'
import type { OutsourcingQualityReceipt, OutsourcingQualityStatus } from '@/types/outsourcingQuality'

const router = useRouter()
const auth = useAuthStore()
type QualitySource = keyof typeof qualitySourcePermissions
const sourceOptions = [
  { value: 'PURCHASE', label: '采购入库' },
  { value: 'OUTSOURCING', label: '外发回货' },
] as const
const statusOptions = [
  { value: 'PENDING', label: '待检' },
  { value: 'CHECKED', label: '已检验' },
] as const
function allowed(source: QualitySource) {
  return canOpenMenu({ key: 'purchase-receipt-records', label: '品质检验', anyPermissions: qualitySourcePermissions[source] }, auth)
}
const canPurchase = computed(() => allowed('PURCHASE'))
const canOutsourcing = computed(() => allowed('OUTSOURCING'))
const visibleSources = computed(() => sourceOptions.filter(option => allowed(option.value)))
const source = ref<QualitySource>('PURCHASE')
const outsourcing = computed(() => source.value === 'OUTSOURCING')
const outsourcingDialog = ref<{ id: string; edit: boolean } | null>(null)
const states: Record<PurchaseReceiptStatus, { label: string; tag: string }> = {
  PENDING_QUALITY: { label: '待检', tag: 'warning' },
  CONFIRMED: { label: '已检验', tag: 'success' },
  RETURNED: { label: '全部退货', tag: 'danger' },
}
const result = ref<{ data: PurchaseReceiptRecordsPage['data'] | OutsourcingQualityReceipt[]; total: number }>({ data: [], total: 0 })
const loading = ref(false)
const loadError = ref('')
const countError = ref(false)
const pendingBySource = ref<Partial<Record<QualitySource, number>>>({})
const countsByStatus = ref<Partial<Record<OutsourcingQualityStatus, number>>>({})
const keyword = ref('')
const appliedKeyword = ref('')
const quality = ref<OutsourcingQualityStatus>('PENDING')
const page = ref(1)
let requestId = 0

const detailOpen = ref(false)
const detailLoading = ref(false)
const detailError = ref('')
const detail = ref<Awaited<ReturnType<typeof fetchPurchaseReceiptRecord>>>()
const detailRecord = ref<PurchaseReceiptRecord>()
const receiptReference = computed(() => {
  if (detail.value?.source !== 'PURCHASE' || !detailRecord.value) return
  const sampleNumber = detail.value.data.sample_number
  return {
    label: sampleNumber ? '打样单号' : '生产任务单号',
    number: sampleNumber || detailRecord.value.production_task_number,
    purchaseOrderNumber: detailRecord.value.purchase_order_number,
  }
})
let detailRequestId = 0

async function loadBatchList(current: number, kind: QualitySource, status: OutsourcingQualityStatus, q: string, showRows: boolean) {
  const params = { quality: status, q, ...(showRows ? { page: page.value } : { page: 1, page_size: 1 }) }
  try {
    const response = kind === 'PURCHASE'
      ? await fetchPurchaseReceiptRecords(params)
      : await fetchOutsourcingQualityReceipts(params)
    if (current !== requestId) return
    const total = 'meta' in response ? response.meta.total : response.total
    if (kind === source.value && q === appliedKeyword.value) countsByStatus.value[status] = total
    if (status === 'PENDING' && !q) pendingBySource.value[kind] = total
    if (showRows) result.value = { data: response.data, total }
  } catch (cause) {
    if (current !== requestId) return
    if (showRows) {
      result.value = { data: [], total: 0 }
      loadError.value = (cause as { response?: { data?: { error?: { message: string } } } })?.response?.data?.error?.message || '品质检验记录加载失败，请重试。'
    } else {
      countError.value = true
    }
  } finally {
    if (showRows && current === requestId) loading.value = false
  }
}
function load() {
  const current = ++requestId
  loading.value = allowed(source.value)
  loadError.value = ''
  countError.value = false
  pendingBySource.value = {}
  countsByStatus.value = {}
  if (!loading.value) {
    result.value = { data: [], total: 0 }
    return
  }
  for (const { value: status } of statusOptions) {
    void loadBatchList(current, source.value, status, appliedKeyword.value, status === quality.value)
  }
  for (const { value: kind } of visibleSources.value) {
    // 未搜索时，当前来源的待检列表同时提供来源角标。
    if (kind !== source.value || appliedKeyword.value) void loadBatchList(current, kind, 'PENDING', '', false)
  }
}
function search() {
  appliedKeyword.value = keyword.value.trim()
  page.value = 1
  load()
}
function reset() {
  keyword.value = ''
  search()
}
function changeTab(value: OutsourcingQualityStatus) {
  quality.value = value
  page.value = 1
  load()
}
async function openDetail(row: PurchaseReceiptRecord) {
  const current = ++detailRequestId
  detailRecord.value = row
  detail.value = undefined
  detailError.value = ''
  detailOpen.value = true
  detailLoading.value = true
  try {
    const record = await fetchPurchaseReceiptRecord(row.id, row.source)
    if (current === detailRequestId) detail.value = record
  } catch {
    if (current === detailRequestId) detailError.value = '入库记录详情加载失败，请关闭后重试。'
  } finally {
    if (current === detailRequestId) detailLoading.value = false
  }
}
function confirmQuality(row: PurchaseReceiptRecord) {
  void router.push({ name: 'material-quality-confirmation', query: { receipt: row.id } })
}
function refreshAfterQualityChange() {
  outsourcingDialog.value = null
  page.value = 1
  load()
}
function switchSource(next: QualitySource) {
  source.value = next
  quality.value = 'PENDING'
  detailOpen.value = false
  detailRequestId++
  outsourcingDialog.value = null
  result.value = { data: [], total: 0 }
  reset()
}
watch([canPurchase, canOutsourcing], ([purchase, external]) => {
  switchSource(external && !purchase ? 'OUTSOURCING' : 'PURCHASE')
}, { immediate: true })
</script>

<template>
  <section class="erp-glass-list" data-testid="purchase-receipt-records-page">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="erp-list-heading"><h1>品质检验</h1></header>
      <form class="erp-list-filters" @submit.prevent="search">
        <div class="erp-list-tabs" role="group" aria-label="检验来源">
          <button v-for="option in visibleSources" :key="option.value" type="button" class="receipt-tab"
            :class="{ active: source === option.value }" :aria-pressed="source === option.value"
            :aria-label="option.label" :aria-describedby="'pending-' + option.value"
            @click="switchSource(option.value)">
            {{ option.label }}<span v-if="pendingBySource[option.value] !== undefined" :id="'pending-' + option.value" class="receipt-count"
              :aria-label="'待检 ' + pendingBySource[option.value] + ' 单'" :title="'待检 ' + pendingBySource[option.value] + ' 单'"
              :class="{ 'has-count': pendingBySource[option.value] }">{{ pendingBySource[option.value] }}</span>
          </button>
        </div>
        <ElInput v-model="keyword" class="receipt-search" aria-label="搜索检验批次" :placeholder="outsourcing ? '任务单号 / 回货单号 / 加工厂' : '单号 / 品名 / 供应商'" :title="outsourcing ? '支持生产任务单号、回货单号、外发单号和加工厂' : '支持生产任务单号、入库单号、采购单号、品名和供应商'" maxlength="200" clearable @clear="search" />
        <div class="erp-list-filter-actions"><ElButton class="erp-button-motion" @click="reset">重置</ElButton><ElButton class="erp-button-motion" type="primary" native-type="submit">应用筛选</ElButton></div>
      </form>
    </section>

    <section class="erp-list-data" aria-label="品质检验记录">
      <nav class="erp-list-toolbar erp-list-tabs" aria-label="品质检验状态">
        <button v-for="option in statusOptions" :key="option.value" type="button" class="receipt-tab"
          :class="{ active: quality === option.value }" :aria-pressed="quality === option.value"
          :aria-label="option.label" :aria-describedby="'count-' + option.value" @click="changeTab(option.value)">
          {{ option.label }}<span v-if="countsByStatus[option.value] !== undefined" :id="'count-' + option.value" class="receipt-count"
            :class="{ 'has-count': countsByStatus[option.value] }">{{ countsByStatus[option.value] }}</span>
        </button>
      </nav>
      <ElAlert v-if="loadError || countError" :title="loadError || '部分检验数量加载失败，请重试。'" type="error" :closable="false" show-icon><ElButton link @click="load()">重新加载</ElButton></ElAlert>
      <div class="erp-list-table-frame">
        <ElTable :key="source" v-loading="loading" :data="loading ? [] : result.data" height="100%" row-key="id" :empty-text="loading ? '正在加载…' : quality === 'PENDING' ? '暂无待检批次' : '暂无已检验批次'">
          <ElTableColumn label="生产任务单号" min-width="148" show-overflow-tooltip><template #default="{ row }">{{ row.production_task_number || '—' }}</template></ElTableColumn>
          <template v-if="outsourcing">
            <ElTableColumn prop="receipt_number" label="回货单号" min-width="166" show-overflow-tooltip />
            <ElTableColumn prop="order_number" label="外发单号" min-width="164" show-overflow-tooltip />
            <ElTableColumn prop="craft_name" label="工艺" min-width="130" show-overflow-tooltip />
            <ElTableColumn label="加工厂" min-width="185" show-overflow-tooltip><template #default="{ row }">{{ row.factory_names.join('、') || '—' }}</template></ElTableColumn>
            <ElTableColumn prop="receipt_date" label="回货日期" min-width="114" />
            <ElTableColumn prop="received_by_name" label="登记人" min-width="106" />
            <ElTableColumn label="状态" width="104"><template #default="{ row }"><span :class="['erp-list-tag', row.status === 'CHECKED' ? 'erp-list-tag--success' : 'erp-list-tag--warning']">{{ row.status === 'CHECKED' ? '已检验' : '待检' }}</span></template></ElTableColumn>
            <ElTableColumn v-if="quality === 'CHECKED'" prop="checked_by_name" label="检验人" min-width="104" />
            <ElTableColumn v-if="quality === 'CHECKED'" label="检验时间" width="156"><template #default="{ row }">{{ formatTime(row.checked_at) }}</template></ElTableColumn>
          </template>
          <template v-else>
            <ElTableColumn prop="inbound_number" label="入库单号" min-width="166" show-overflow-tooltip />
            <ElTableColumn label="采购单号" min-width="164" show-overflow-tooltip><template #default="{ row }">{{ row.purchase_order_number || '—' }}</template></ElTableColumn>
            <ElTableColumn prop="material_section_display" label="材料分区" min-width="170" show-overflow-tooltip />
            <ElTableColumn label="品名" min-width="160" show-overflow-tooltip><template #default="{ row }">{{ formatInboundProductField(row.product_summary, 'product_name') }}</template></ElTableColumn>
            <ElTableColumn label="货号" min-width="108" show-overflow-tooltip><template #default="{ row }">{{ formatInboundProductField(row.product_summary, 'item_number') }}</template></ElTableColumn>
            <ElTableColumn label="供应商" min-width="185" show-overflow-tooltip><template #default="{ row }">{{ row.supplier_names.join('、') || '—' }}</template></ElTableColumn>
            <ElTableColumn label="采购批次" width="98"><template #default="{ row }">{{ row.batch_number == null ? '—' : `第 ${row.batch_number} 批` }}</template></ElTableColumn>
            <ElTableColumn prop="inbound_date" label="登记日期" min-width="114" />
            <ElTableColumn prop="received_by_name" label="登记人" min-width="106" show-overflow-tooltip />
            <ElTableColumn prop="line_count" label="材料项数" width="92" align="right" />
            <ElTableColumn label="状态" width="104"><template #default="{ row }"><span class="erp-list-tag" :class="`erp-list-tag--${states[row.status as PurchaseReceiptStatus].tag}`">{{ states[row.status as PurchaseReceiptStatus].label }}</span></template></ElTableColumn>
            <ElTableColumn v-if="quality === 'CHECKED'" label="检验人" min-width="104" show-overflow-tooltip><template #default="{ row }">{{ row.quality_confirmed_by_name || '—' }}</template></ElTableColumn>
            <ElTableColumn v-if="quality === 'CHECKED'" label="检验时间" width="156"><template #default="{ row }">{{ formatTime(row.quality_confirmed_at) }}</template></ElTableColumn>
          </template>
          <ElTableColumn label="操作" width="72" fixed="right" align="center">
            <template #default="{ row }">
              <ElDropdown :persistent="false" trigger="click" placement="bottom-end">
                <ActionSelectButton :aria-label="`${outsourcing ? row.receipt_number : row.inbound_number} 选择操作`" />
                <template #dropdown><ElDropdownMenu>
                  <template v-if="outsourcing">
                    <ElDropdownItem @click="outsourcingDialog = { id: row.id, edit: false }">查看详情</ElDropdownItem>
                    <ElDropdownItem v-if="row.status === 'PENDING' && row.can_confirm" @click="outsourcingDialog = { id: row.id, edit: true }">品质确认</ElDropdownItem>
                  </template>
                  <template v-else>
                    <ElDropdownItem @click="openDetail(row)">查看详情</ElDropdownItem>
                    <ElDropdownItem v-if="quality === 'PENDING' && row.can_quality_confirm" @click="confirmQuality(row)">品质确认</ElDropdownItem>
                  </template>
                </ElDropdownMenu></template>
              </ElDropdown>
            </template>
          </ElTableColumn>
        </ElTable>
      </div>
      <footer class="erp-list-footer"><span>共 {{ result.total }} 条</span><ElPagination v-model:current-page="page" :page-size="20" :total="result.total" layout="prev, pager, next" @current-change="load()" /></footer>
    </section>

    <OutsourcingQualityDialog v-if="outsourcingDialog" :key="outsourcingDialog.id" :id="outsourcingDialog.id" :edit="outsourcingDialog.edit" @close="outsourcingDialog = null" @updated="refreshAfterQualityChange" />
    <AppWindowDialog v-model="detailOpen" title="入库记录详情" width="80vw" :height="600" @closed="detailRequestId++">
      <div v-loading="detailLoading" class="receipt-detail">
        <ElAlert v-if="detailError" :title="detailError" type="error" :closable="false" />
        <template v-if="detail?.source === 'PURCHASE'">
          <PurchaseInboundHistory :purchase-order-id="detail.data.purchase_order_id" :inbounds="[detail.data]" :receipt-reference="receiptReference" embedded expand-single>
            <template #material-details="{ quantity }">
              <ReceiptRecordMaterialTables :receipt="{ ...detail, productionTaskNumber: detailRecord?.production_task_number, formatQuantity: quantity }" />
            </template>
          </PurchaseInboundHistory>
        </template>
      </div>
    </AppWindowDialog>
  </section>
</template>

<style scoped>
.receipt-search { width: min(250px, 100%); }
.receipt-tab { position: relative; overflow: visible; }
.receipt-count {
  position: absolute; top: -6px; right: -5px; z-index: 1;
  display: grid; place-items: center; box-sizing: border-box; min-width: 16px; height: 16px; padding: 0 3px;
  border-radius: 999px; background: var(--erp-color-text-secondary); color: #fff;
  font-size: 11px; font-weight: 600; line-height: 1; font-variant-numeric: tabular-nums;
}
.receipt-count.has-count { background: var(--erp-color-danger); }
.receipt-detail { min-height: 120px; }
</style>
