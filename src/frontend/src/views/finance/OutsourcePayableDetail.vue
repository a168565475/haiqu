<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { RouteLocationRaw } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { confirmOutsourcePayable, fetchOutsourcePayable, fetchPayableFactories, priceOutsourcePayable, reviewOutsourcePayableManualLines } from '@/api/financeOutsourcePayables'
import type { ManualPayableReview, OutsourcePayableDetail, OutsourcePayablePricing, PayableFactoryOption } from '@/types/financeOutsourcePayables'
import { outsourcePayableSources, outsourcePayableStatuses } from '@/types/financeOutsourcePayables'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import OutsourcingQualityDialog from '@/components/outsourcing/OutsourcingQualityDialog.vue'
import OutsourcePayableManualReview from './OutsourcePayableManualReview.vue'
import { compactDecimal } from '@/utils/compactDecimal'
import { isPositivePieceCount } from '@/utils/outsourcingQuantities'
import { formatTime } from '@/views/procurement/purchaseOrderDetailDisplay'

const props = defineProps<{ id: string }>()
const emit = defineEmits<{ close: []; updated: []; 'open-record': [id: string] }>()
const auth = useAuthStore()
const has = (code: string) => !!auth.user?.is_superuser || auth.hasPermission(code)
const detail = ref<OutsourcePayableDetail>()
const editing = computed(() => has('finance.change_outsourcepayable') &&
  (detail.value?.status === 'WAITING_PRICE' || detail.value?.status === 'WAITING_FINANCE_CONFIRM'))
const mayConfirm = computed(() => has('finance.confirm_outsourcepayable') && detail.value?.status === 'WAITING_FINANCE_CONFIRM')
const showQuality = ref(false)
const canReadQuality = computed(() => has('outsourcing.view_outsourcingqualityreceipt') || has('outsourcing.confirm_outsourcingqualityreceipt'))
const orderLink = computed<RouteLocationRaw | null>(() => {
  const row = detail.value
  if (!row) return null
  if (row.source_kind === 'DIRECT' && has('outsourcing.manage_cutpieceprinting')) {
    return { name: 'cut-piece-printing-detail', params: { id: row.order_id } }
  }
  if (!has('outsourcing.view_outsourcingorder')) return null
  return row.source_kind === 'DIRECT' || row.source_snapshot.source_order_kind === 'PLAN'
    ? { name: 'workshop-outsourcing-tube-detail', params: { id: row.order_id } }
    : null
})
const loading = ref(false)
const saving = ref(false)
const stale = ref(false)
const error = ref('')
const factories = ref<PayableFactoryOption[]>([])
const factoryError = ref('')
const loadingFactories = ref(false)
const coverage = ref(false)
const reviews = ref<ManualPayableReview[]>([])
const reviewsReady = ref(true)
const canReviewConfirmed = computed(() => detail.value?.status === 'WAITING_PAYMENT' && has('finance.change_outsourcepayable')
  && detail.value.manual_candidates.some(row => row.editable))
const unresolved = computed(() => detail.value?.manual_candidates.some(row => !row.decision))
const form = reactive({ price: '', area: '', factory: '', reference: '', coveredQty: '', coveredAmount: '' })
const mayEditFactory = computed(() => !!detail.value && !Number(detail.value.prior_quantity) && !detail.value.source_snapshot.billing_factory_id)
const mayEditArea = computed(() => detail.value?.price_unit === 'SQUARE_METER' && !Number(detail.value.prior_quantity) && !detail.value.source_snapshot.billing_unit_area_sqm)
let active = true
let factoryRequest = 0
onUnmounted(() => { active = false })

function show(row: OutsourcePayableDetail) {
  detail.value = row
  form.price = compactDecimal(row.unit_price ?? row.reference_unit_price, '')
  form.area = compactDecimal(row.unit_area_sqm, '')
  form.factory = row.factory_id || ''
  factories.value = row.factory_id ? [{ id: row.factory_id, name: row.factory_name }] : []
  form.reference = row.coverage_reference
  form.coveredQty = row.coverage_reference ? compactDecimal(row.coverage_quantity, '') : ''
  form.coveredAmount = row.coverage_reference ? compactDecimal(row.coverage_amount, '') : ''
  coverage.value = !!row.coverage_reference
}
const hasEdits = computed(() => {
  const row = detail.value
  if (!row) return false
  return (reviews.value.length > 0 || form.price !== compactDecimal(row.unit_price ?? row.reference_unit_price, '') || form.area !== compactDecimal(row.unit_area_sqm, '')
    || form.factory !== (row.factory_id || '') || coverage.value !== !!row.coverage_reference
    || (coverage.value && (form.reference !== row.coverage_reference || form.coveredQty !== compactDecimal(row.coverage_quantity, '')
      || form.coveredAmount !== compactDecimal(row.coverage_amount, ''))))
})
const canSave = computed(() => reviewsReady.value && form.price.trim() && form.factory && (detail.value?.price_unit !== 'SQUARE_METER' || form.area.trim())
  && (!coverage.value || (form.reference.trim() && isPositivePieceCount(form.coveredQty) && form.coveredAmount.trim())))

function errorText(cause: unknown, fallback: string) {
  if (!axios.isAxiosError(cause)) return fallback
  const errorBody = cause.response?.data?.error
  return Object.values(errorBody?.field_errors || {}).flat().filter(value => typeof value === 'string').join('；') || errorBody?.message || fallback
}
async function load() {
  loading.value = true
  error.value = ''
  stale.value = false
  try {
    const row = await fetchOutsourcePayable(props.id)
    if (active) show(row)
  } catch (cause) {
    if (active) { detail.value = undefined; error.value = errorText(cause, '外发应付明细加载失败，请重新读取。') }
  } finally {
    if (active) loading.value = false
  }
}
async function loadFactories(query: string) {
  if (!detail.value) return
  const request = ++factoryRequest
  loadingFactories.value = true
  factoryError.value = ''
  try {
    const result = await fetchPayableFactories(query, detail.value.source_snapshot.craft_id)
    if (active && request === factoryRequest) factories.value = result
  } catch (cause) {
    if (active && request === factoryRequest) { factories.value = []; factoryError.value = errorText(cause, '加工厂加载失败，请重试。') }
  } finally {
    if (active && request === factoryRequest) loadingFactories.value = false
  }
}
async function submit(action: 'price' | 'priceAndConfirm' | 'confirm' | 'manual') {
  const row = detail.value
  if (!row || saving.value || stale.value || loading.value) return
  if ((action === 'price' || action === 'priceAndConfirm') && (!editing.value || !canSave.value)) return
  if (action === 'confirm' && (!mayConfirm.value || hasEdits.value || unresolved.value)) return
  if (action === 'manual' && (!canReviewConfirmed.value || !reviews.value.length || !reviewsReady.value)) return
  saving.value = true
  error.value = ''
  try {
    if (action === 'price' || action === 'priceAndConfirm') {
      const input: OutsourcePayablePricing = { unit_price: form.price.trim() }
      if (action === 'priceAndConfirm') input.confirm = true
      if (mayEditFactory.value && row.factory_id !== form.factory) input.factory_id = form.factory
      if (mayEditArea.value && compactDecimal(row.unit_area_sqm, '') !== form.area.trim()) input.unit_area_sqm = form.area.trim()
      if (reviews.value.length) input.manual_reviews = reviews.value
      if (coverage.value || row.coverage_reference) {
        input.coverage_reference = coverage.value ? form.reference.trim() : ''
        input.coverage_quantity = coverage.value ? form.coveredQty.trim() : '0'
        input.coverage_amount = coverage.value ? form.coveredAmount.trim() : '0'
      }
      const result = await priceOutsourcePayable(row.id, input, row.etag)
      if (active) { show(result); ElMessage.success(action === 'priceAndConfirm' ? '核价已保存并确认应付' : '核价已保存') }
    } else if (action === 'manual') {
      const result = await reviewOutsourcePayableManualLines(row.id, reviews.value, row.etag)
      if (active) { show(result); ElMessage.success('手录核对已保存') }
    } else {
      await ElMessageBox.confirm(`确认${row.factory_name}的加工费 ${row.amount} 元？归属月份为 ${row.business_month}。`, '财务确认应付',
        { type: 'warning', confirmButtonText: '确认应付', cancelButtonText: '取消' })
      if (!active) return
      const result = await confirmOutsourcePayable(row.id, row.etag)
      if (active) { show(result); ElMessage.success('外发应付已确认') }
    }
    if (active) emit('updated')
  } catch (cause) {
    if (!active || cause === 'cancel' || cause === 'close') return
    stale.value = axios.isAxiosError(cause) && cause.response?.status === 412
    error.value = stale.value ? '原记录已经更新，请重新读取后核对。' : errorText(cause, '操作未完成，请重试。')
  } finally {
    if (active) saving.value = false
  }
}
function close() { if (!saving.value) emit('close') }
onMounted(load)
</script>

<template>
  <AppWindowDialog :model-value="true" title="外发应付明细" :width="850" :minimizable="false" :close-on-click-modal="false"
    :close-on-press-escape="!saving" :show-close="!saving" @update:model-value="close">
    <div v-loading="loading" class="outsource-detail">
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <el-button v-if="!detail || stale" link @click="load">重新读取</el-button>
      </el-alert>
      <template v-if="detail">
        <dl class="fields">
          <div><dt>生产任务单号</dt><dd>{{ detail.production_task_number || '—' }}</dd></div>
          <div><dt>应付单号</dt><dd>{{ detail.number }}</dd></div>
          <div><dt>状态</dt><dd>{{ outsourcePayableStatuses[detail.payment_status || detail.status] }}</dd></div>
          <div><dt>加工厂</dt><dd>
            <RouterLink v-if="detail.confirmed_at && detail.factory_id && has('finance.view_supplierledger')" title="查看本月加工厂往来"
              :to="{ name: 'finance-supplier-ledger', query: { month: detail.business_month, factory_id: detail.factory_id, detail: 'factory:' + detail.factory_id } }">{{ detail.factory_name }}</RouterLink>
            <span v-else>{{ detail.factory_name || '待核对' }}</span>
          </dd></div>
          <div><dt>归属月份</dt><dd>{{ detail.business_month }}</dd></div>
          <div><dt>应付金额</dt><dd>{{ detail.amount === null ? '待核价' : detail.amount + ' 元' }}</dd></div>
          <template v-if="detail.offset_amount !== null && detail.remaining_amount !== null">
            <div><dt>累计抵账</dt><dd>{{ detail.offset_amount }} 元</dd></div>
            <div><dt>剩余可付</dt><dd>{{ detail.remaining_amount }} 元</dd></div>
          </template>
          <template v-if="detail.adjustment_of_id">
            <div><dt>此前确认数量</dt><dd>{{ compactDecimal(detail.prior_quantity) }} {{ detail.unit }}</dd></div>
            <div><dt>此前确认金额</dt><dd>{{ detail.prior_amount }} 元</dd></div>
            <div><dt>差额调整</dt><dd><el-button link type="primary" @click="emit('open-record', detail.adjustment_of_id)">查看原应付</el-button></dd></div>
          </template>
          <template v-if="detail.confirmed_at">
            <div><dt>财务确认人</dt><dd>{{ detail.confirmed_by_name }}</dd></div>
            <div><dt>确认时间</dt><dd>{{ formatTime(detail.confirmed_at) }}</dd></div>
            <div><dt>到期月份</dt><dd>{{ detail.due_month || '—' }}</dd></div>
          </template>
        </dl>
        <h3>{{ outsourcePayableSources[detail.source_kind] }}来源</h3>
        <dl class="fields">
          <div><dt>{{ detail.source_kind === 'DIRECT' ? '交接单号' : '回货单号' }}</dt><dd>{{ detail.source_number }}</dd></div>
          <div><dt>{{ detail.source_kind === 'DIRECT' ? '实际交接日期' : '回货日期' }}</dt><dd>{{ detail.business_date }}</dd></div>
          <div><dt>登记人</dt><dd>{{ detail.source_snapshot.actor_name || '—' }}</dd></div>
          <div><dt>{{ detail.source_kind === 'DIRECT' ? '原丝印单号' : '外发单号' }}</dt><dd>
            <RouterLink v-if="orderLink" :to="orderLink">{{ detail.order_number }}</RouterLink><span v-else>{{ detail.order_number }}</span>
          </dd></div>
          <div><dt>产品 / 部件</dt><dd>{{ detail.product_name }} / {{ detail.part_name }}</dd></div>
          <div><dt>工序</dt><dd>{{ detail.craft_name }}</dd></div>
          <template v-if="detail.source_kind === 'QUALITY'">
            <div><dt>本次实收</dt><dd>{{ compactDecimal(detail.source_snapshot.received_quantity) }} {{ detail.unit }}</dd></div>
            <div><dt>合格数 / 不良数</dt><dd>{{ compactDecimal(detail.source_snapshot.accepted_quantity) }} / {{ compactDecimal(detail.source_snapshot.defective_quantity) }} {{ detail.unit }}</dd></div>
            <div><dt>检验人</dt><dd>{{ detail.source_snapshot.checked_by_name || '—' }}</dd></div>
            <div><dt>检验时间</dt><dd>{{ formatTime(detail.source_snapshot.checked_at) }}</dd></div>
            <div v-if="canReadQuality"><dt>质检记录</dt><dd><el-button link type="primary" @click="showQuality = true">查看原质检</el-button></dd></div>
          </template>
          <template v-else>
            <div><dt>交接数量</dt><dd>{{ compactDecimal(detail.source_snapshot.dispatched_quantity) }} {{ detail.unit }}</dd></div>
            <div><dt>接收车缝厂</dt><dd>{{ detail.source_snapshot.receiver_factory_name || '—' }}</dd></div>
            <div><dt>车缝单号</dt><dd>{{ detail.source_snapshot.sewing_order_number || '—' }}</dd></div>
          </template>
        </dl>
        <h3>加工费核价</h3>
        <dl class="fields">
          <div><dt>{{ detail.adjustment_of_id ? '本次调整数量' : '来源数量' }}</dt><dd>{{ compactDecimal(detail.quantity) }} {{ detail.unit }}</dd></div>
          <div><dt>计价单位</dt><dd>元/{{ detail.price_unit === 'SQUARE_METER' ? '㎡' : detail.unit }}</dd></div>
          <div><dt>参考单价</dt><dd>{{ compactDecimal(detail.reference_unit_price) }}</dd></div>
          <div v-if="detail.price_unit === 'SQUARE_METER'"><dt>单支面积（㎡）</dt><dd>
            <el-input v-if="editing && mayEditArea" v-model="form.area" inputmode="decimal" aria-label="单支面积" :disabled="saving || stale" />
            <span v-else>{{ compactDecimal(detail.unit_area_sqm) }}</span>
          </dd></div>
          <div v-if="editing && mayEditFactory"><dt>核实加工厂</dt><dd>
            <el-select v-model="form.factory" aria-label="核实加工厂" filterable remote :remote-method="loadFactories" :loading="loadingFactories" :disabled="saving || stale"
              @visible-change="$event && loadFactories('')"><el-option v-for="f in factories" :key="f.id" :label="f.name" :value="f.id" /></el-select>
            <el-alert v-if="factoryError" :title="factoryError" type="error" :closable="false" />
          </dd></div>
          <div><dt>核定单价</dt><dd>
            <el-input v-if="editing" v-model="form.price" inputmode="decimal" aria-label="核定单价" :disabled="saving || stale" />
            <span v-else>{{ compactDecimal(detail.unit_price) }}</span>
          </dd></div>
        </dl>
        <OutsourcePayableManualReview :candidates="detail.manual_candidates" :unit="detail.unit"
          :can-edit="editing || canReviewConfirmed" :disabled="saving || stale"
          @change="(changes, ready) => { reviews = changes; reviewsReady = ready }" />
        <el-alert v-if="unresolved && detail.status === 'WAITING_FINANCE_CONFIRM'" type="warning" :closable="false"
          title="还有手录明细待核对。请逐笔选择核对结果，保存核价后再确认应付。" />
        <div v-if="Number(detail.manual_coverage_quantity) || Number(detail.manual_coverage_amount)">
          手录已覆盖 {{ compactDecimal(detail.manual_coverage_quantity) }} {{ detail.unit }}，{{ detail.manual_coverage_amount }} 元。
        </div>
        <el-checkbox v-if="editing" v-model="coverage" :disabled="saving || stale">另有同一笔加工费的旧账凭证</el-checkbox>
        <dl v-if="coverage" class="fields">
          <div><dt>原凭证号及行号</dt><dd><el-input v-if="editing" v-model="form.reference" aria-label="原凭证号及行号" :disabled="saving || stale" /><span v-else>{{ detail.coverage_reference }}</span></dd></div>
          <div><dt>已覆盖数量（{{ detail.unit }}）</dt><dd><el-input v-if="editing" v-model="form.coveredQty" inputmode="numeric" placeholder="正整数" aria-label="已覆盖数量" :disabled="saving || stale" /><span v-else>{{ compactDecimal(detail.coverage_quantity) }}</span></dd></div>
          <div><dt>已覆盖金额（元）</dt><dd><el-input v-if="editing" v-model="form.coveredAmount" inputmode="decimal" aria-label="已覆盖金额" :disabled="saving || stale" /><span v-else>{{ detail.coverage_amount }}</span></dd></div>
        </dl>
        <el-alert v-if="Number(detail.paper_coverage_difference)" type="warning" :closable="false"
          :title="'旧账凭证与核价的覆盖金额相差 ' + detail.paper_coverage_difference + ' 元，请核对原凭证。'" />
        <el-alert v-if="Number(detail.manual_coverage_difference)" type="warning" :closable="false"
          :title="'财务手录与核价的覆盖金额相差 ' + detail.manual_coverage_difference + ' 元，请核对手录明细。'" />
      </template>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="close">关闭</el-button>
      <el-button v-if="editing" :disabled="loading || stale || !canSave" :loading="saving" @click="submit('price')">保存核价</el-button>
      <el-button v-if="editing && has('finance.confirm_outsourcepayable') && !unresolved" type="primary" :disabled="loading || stale || !canSave" :loading="saving" @click="submit('priceAndConfirm')">保存并确认应付</el-button>
      <el-button v-if="canReviewConfirmed" type="primary" :disabled="loading || stale || !reviews.length || !reviewsReady" :loading="saving" @click="submit('manual')">保存手录核对</el-button>
      <el-button v-if="mayConfirm" type="primary" :disabled="loading || stale || hasEdits || unresolved" :loading="saving" @click="submit('confirm')">财务确认</el-button>
    </template>
  </AppWindowDialog>
  <OutsourcingQualityDialog v-if="showQuality && detail" :id="detail.source_id" :edit="false" read-only @close="showQuality = false" />
</template>

<style scoped>
.outsource-detail { display: grid; gap: 14px; padding: 16px 20px; }
.outsource-detail h3 { margin: 0; font-size: 15px; font-weight: 600; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(178px, 1fr)); gap: 13px 22px; margin: 0; }
.fields dt { color: var(--el-text-color-secondary); font-size: 12px; margin-bottom: 3px; }
.fields dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
</style>
