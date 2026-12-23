<script setup lang="ts">
import { ref, watch } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue'
import ProductListSummary from '@/components/common/ProductListSummary.vue'
import { fetchAssemblyCandidates } from '@/api/finishedReceipts'
import type { AssemblyCandidate, AssemblyCandidateProduct } from '@/types/finishedReceipts'

const props = defineProps<{ warehouseDirect?: boolean }>()
const emit = defineEmits<{ select: [planId: string] }>()
const visible = defineModel<boolean>({ default: false })
const q = ref(''), page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const rows = ref<AssemblyCandidate[]>([])
let selectedPlanId = '', sequence = 0
async function load() {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    const data = await fetchAssemblyCandidates({ q: q.value.trim(), page: page.value, page_size: 20 }, props.warehouseDirect)
    if (sequence !== current) return
    rows.value = data.items
    total.value = data.total
  } catch {
    if (sequence !== current) return
    error.value = '装配计划读取失败，请重试。'
    rows.value = []
    total.value = 0
  } finally {
    if (sequence === current) loading.value = false
  }
}
function search() { page.value = 1; void load() }
watch(visible, value => { if (value) search() })
function select(row: AssemblyCandidate) { selectedPlanId = row.id; visible.value = false }
function handleClosed() {
  if (selectedPlanId) emit('select', selectedPlanId)
  selectedPlanId = ''
}
function label(row: AssemblyCandidate, key: 'product_name' | 'product_number' | 'specification') {
  return [...new Set(row.products.map(p => p[key] || '—'))].join('、')
}
function quantity(row: AssemblyCandidate, key: 'order_quantity' | 'received_total') {
  const units = new Map<string, number>()
  for (const p of row.products) units.set(p.unit_name, (units.get(p.unit_name) ?? 0) + p[key])
  return Array.from(units, ([unit, value]) => value.toLocaleString('zh-CN') + ' ' + unit).join('、')
}
function detail(product: AssemblyCandidateProduct) {
  return { ...product, name: product.product_name, quantity: product.order_quantity.toLocaleString('zh-CN') + ' ' + product.unit_name }
}
</script>
<template>
  <AppWindowDialog v-model="visible" title="选择成品入库订单" :width="1180" :height="660" class="fg-window" destroy-on-close @closed="handleClosed">
    <div class="fg-picker">
      <div class="fg-filters">
        <ElInput v-model="q" placeholder="搜索任务单号、排产单号、品号、品名或颜色" @keyup.enter="search" />
        <ElButton @click="search">查询</ElButton>
      </div>
      <ElAlert v-if="error" :title="error" type="error" />
      <div class="fg-table-card" v-loading="loading">
        <div class="fg-table-scroll">
          <table class="fg-table compact">
            <colgroup><col v-for="(width, i) in [132,135,115,0,128,150,115,110,75]" :key="i" :style="width ? {width:width+'px'} : {}"></colgroup>
            <thead><tr><th>生产任务单号</th><th>装配计划</th><th>品号</th><th>品名</th><th>规格</th><th>颜色</th><th class="num">订单量</th><th class="num">已入库</th><th>操作</th></tr></thead>
            <tbody><tr v-for="row in rows" :key="row.id">
              <td>{{ row.task_number }}</td><td>{{ row.schedule_number }}</td>
              <td :title="label(row, 'product_number')">{{ label(row, 'product_number') }}</td>
              <td :title="label(row, 'product_name')">{{ label(row, 'product_name') }}</td>
              <td :title="label(row, 'specification')">{{ label(row, 'specification') }}</td>
              <td>
                <ElTooltip :trigger="['hover','focus']" :show-after="250" placement="bottom" popper-class="product-details-popper">
                  <template #content><ProductDetailsTable :products="row.products.map(detail)" show-quantity /></template>
                  <ProductListSummary :label="row.products[0]?.color || '—'" :count="row.products.length" tabindex="0" />
                </ElTooltip>
              </td>
              <td class="num" :title="quantity(row, 'order_quantity')">{{ quantity(row, 'order_quantity') }}</td>
              <td class="num" :title="quantity(row, 'received_total')">{{ quantity(row, 'received_total') }}</td>
              <td><ElButton link type="primary" @click="select(row)">选择</ElButton></td>
            </tr></tbody>
          </table>
          <div v-if="!loading && !rows.length" class="fg-empty">暂无有权限办理的装配计划</div>
        </div>
      </div>
    </div>
    <template #footer>
      <ElPagination v-model:current-page="page" :total="total" :page-size="20" layout="total, prev, pager, next" @current-change="load" />
      <ElButton @click="visible = false">取消</ElButton>
    </template>
  </AppWindowDialog>
</template>
