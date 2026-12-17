<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal'
import { onPageReturn } from '@/composables/usePageActive'
import ReceiptBatchColors from './ReceiptBatchColors.vue'
import { outboundSummary } from './finishedOutboundSummary'
import { computed, onMounted, ref, watch } from 'vue'
import { AxiosError } from 'axios'
import { useRoute, useRouter } from 'vue-router'
import { fetchFinishedGoodsFilterOptions, fetchFinishedGoodsOutbounds } from '@/api/inventory'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { vHorizontalOverflow } from '@/directives/horizontalOverflow'
import type { FinishedGoodsOutbound, MaterialReceivingOptions } from '@/types/inventory'

const route = useRoute(), router = useRouter()
const rows = ref<FinishedGoodsOutbound[]>([]), total = ref(0), loading = ref(false), errorMessage = ref(''), optionsError = ref('')
const page = ref(1), pageSize = ref(50), keyword = ref(String(route.query.q || '')), warehouse = ref(String(route.query.warehouse_id || ''))
const applied = ref({ q: keyword.value, warehouseId: warehouse.value })
const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] })
const taskId = computed(() => String(route.query.production_task_id || ''))
const productLineId = computed(() => String(route.query.product_line_id || ''))
const planId = computed(() => String(route.query.schedule_product_id || ''))
const money = (value: string | number | null | undefined) => compactDecimal(Number(value || 0).toFixed(2))
const documents = computed(() => rows.value.map(row => ({ row, lines: outboundSummary(row) })))
const message = (error: unknown) => error instanceof AxiosError ? (error.response?.data as { error?: { message?: string } })?.error?.message || '出库记录读取失败，请重试。' : '出库记录读取失败，请重试。'
let sequence = 0
async function load() {
  const current = ++sequence
  loading.value = true; errorMessage.value = ''
  try {
    const result = await fetchFinishedGoodsOutbounds({
      production_task_id: taskId.value || undefined, product_line_id: productLineId.value || undefined,
      schedule_product_id: planId.value || undefined,
      q: applied.value.q || undefined, warehouse_id: applied.value.warehouseId || undefined,
      page: page.value, page_size: pageSize.value,
    })
    if (current !== sequence) return
    rows.value = result.items; total.value = result.total
  } catch (error) {
    if (current === sequence) { rows.value = []; total.value = 0; errorMessage.value = message(error) }
  } finally { if (current === sequence) loading.value = false }
}
function search() { applied.value = { q: keyword.value.trim(), warehouseId: warehouse.value }; page.value = 1; void load() }
function reset() { keyword.value = ''; warehouse.value = ''; search() }
function resizePage() { page.value = 1; void load() }
function goDetail(id: string) {
  void router.push({ name: 'finished-goods-outbound-detail', params: { outboundId: id },
    query: { ...route.query, q: applied.value.q || undefined, warehouse_id: applied.value.warehouseId || undefined } })
}
watch(() => [taskId.value, productLineId.value, planId.value], () => { page.value = 1; void load() }, { immediate: true })
onPageReturn(load)
onMounted(async () => {
  try { options.value = await fetchFinishedGoodsFilterOptions() }
  catch (error) { optionsError.value = message(error) }
})
const columns = [
  ['生产任务单号', 125], ['出货单号', 145], ['产品编码', 105], ['产品名称', 112], ['货号', 86],
  ['材质', 83], ['规格', 115], ['颜色', 129], ['来源入库批次', 152], ['订单数量', 93], ['入库数量', 93], ['出库数量', 93],
  ['单位', 65], ['出库仓库', 126], ['库位', 104], ['出货日期', 112], ['出库负责人', 107],
  ['装卸费用', 91], ['其他费用', 91], ['操作', 112],
] as const
</script>

<template>
  <section class="outbound-list-page erp-glass-list">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="erp-list-heading"><h1>成品出库记录</h1></header>
      <div class="outbound-filters erp-list-filters">
        <ElInput v-model="keyword" clearable placeholder="搜索出货单号、生产任务单号或产品信息" @keyup.enter="search" @clear="search" />
        <ElSelect v-model="warehouse" clearable placeholder="全部仓库" @change="search">
          <ElOption v-for="item in options.warehouses" :key="item.id" :value="item.id" :label="item.warehouse_name" />
        </ElSelect>
        <div class="erp-list-filter-actions">
          <ElButton class="erp-button-motion" @click="reset">重置</ElButton>
          <ElButton class="erp-button-motion" type="primary" @click="search">应用筛选</ElButton>
        </div>
      </div>
    </section>
    <section class="erp-list-data">
      <ElAlert v-if="errorMessage || optionsError" :title="errorMessage || optionsError" type="error" :closable="false" show-icon />
      <div v-loading="loading" class="erp-list-table-frame">
        <div v-horizontal-overflow class="erp-list-table-scroll scroll-actions-container">
          <table class="outbound-table erp-list-native-table erp-list-native-table--nowrap">
            <colgroup><col v-for="[name, width] in columns" :key="name" :style="{ width: width + 'px' }" /></colgroup>
            <thead><tr><th v-for="[name] in columns" :key="name" :class="{ 'scroll-actions-cell': name === '操作' }" :title="name === '入库数量' ? '来源入库批次的原始入库数量' : name">{{ name }}</th></tr></thead>
            <tbody>
              <template v-for="({ row, lines }, rowIndex) in documents" :key="row.id">
                <tr v-for="(line, index) in lines" :key="line?.id || row.id" :class="{ 'last-document': rowIndex === rows.length - 1 }">
                  <td><strong>{{ line?.task_number_snapshot || row.task_number_snapshot || '—' }}</strong></td>
                  <td v-if="index === 0" class="document-cell" :rowspan="lines.length" :title="row.outbound_number">{{ row.outbound_number }}</td>
                  <td :title="line?.product_code_snapshot">{{ line?.product_code_snapshot || '—' }}</td>
                  <td :title="line?.product_name_snapshot">{{ line?.product_name_snapshot || '—' }}</td>
                  <td :title="line?.item_number_snapshot">{{ line?.item_number_snapshot || '—' }}</td><td :title="line?.material_snapshot">{{ line?.material_snapshot || '—' }}</td>
                  <td :title="line?.specification_snapshot">{{ line?.specification_snapshot || '—' }}</td>
                  <td><ReceiptBatchColors v-if="line && line.products.length > 1" :products="line.products" quantity-label="本次出库" />
                    <template v-else>{{ line?.products[0]?.color || '—' }}</template></td>
                  <td :title="line?.receipt_number">{{ line?.receipt_number || '—' }}</td>
                  <td class="num" :title="line?.order_quantity">{{ line?.order_quantity || '—' }}</td>
                  <td class="num" :title="line?.received_quantity">{{ line?.received_quantity || '—' }}</td>
                  <td class="num" :title="line?.outbound_quantity">{{ line?.outbound_quantity || '—' }}</td>
                  <td :title="line?.unit_name">{{ line?.unit_name || '—' }}</td>
                  <td :title="line?.warehouse_name">{{ line?.warehouse_name || '—' }}</td>
                  <td :title="line?.location_number">{{ line?.location_number || '—' }}</td>
                  <template v-if="index === 0">
                    <td class="document-cell" :rowspan="lines.length">{{ row.shipment_date || '—' }}</td>
                    <td class="document-cell" :rowspan="lines.length">{{ row.responsible_employee_name || row.responsible_name_snapshot || '—' }}</td>
                    <td class="num document-cell" :rowspan="lines.length">{{ money(row.loading_fee) }}</td><td class="num document-cell" :rowspan="lines.length">{{ money(row.other_fee) }}</td>
                    <td class="scroll-actions-cell document-cell" :rowspan="lines.length"><ElButton link type="primary" @click="goDetail(row.id)">查看出货单</ElButton></td>
                  </template>
                </tr>
              </template>
              <tr v-if="!rows.length && !loading"><td :colspan="columns.length" class="empty">暂无出库记录</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <footer class="erp-list-footer"><span>共 {{ total }} 张</span><ElPagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20,50,100]" :total="total" layout="sizes, prev, pager, next" @current-change="load" @size-change="resizePage" /></footer>
    </section>
  </section>
</template>

<style scoped lang="scss">
.outbound-filters > :deep(.el-input) { width: 300px; min-width: 230px; max-width: 410px; flex: 1 1 260px; }
.outbound-filters > :deep(.el-select) { width: 150px; flex: 0 0 150px; }
.outbound-filters .erp-list-filter-actions { margin-left: 0; flex-wrap: wrap; }
.outbound-table { min-width: 2139px; }
// 合并单元格后的 DOM 末格不一定是表格末列，边界按实际列和单据分组处理。
.outbound-table td:last-child:not(.scroll-actions-cell):not(.empty) { border-right: 1px solid var(--erp-table-border); }
.outbound-table .last-document .document-cell { border-bottom: 0; }
.outbound-list-page .el-alert { flex: none; margin-bottom: 10px; }
</style>
