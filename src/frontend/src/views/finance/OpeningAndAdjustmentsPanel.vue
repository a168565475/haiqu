<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listOpeningPayables, listPayableAdjustments, voidOpeningPayable, voidPayableAdjustment } from '@/api/financeOpeningAdjustments'
import type { OpeningPayable, PayableAdjustment } from '@/types/financeOpeningAdjustments'
import { useAuthStore } from '@/stores/auth'
import { ledgerMoney, ledgerRequestError } from './supplierLedgerDisplay'

const props = defineProps<{
  partyType: 'SUPPLIER' | 'FACTORY'
  externalQuery?: string
  externalSubTab?: 'opening' | 'adjustment'
}>()
const emit = defineEmits<{ clearSearch: [] }>()
const auth = useAuthStore()
const canVoid = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.confirm_purchasepayable'))

const subTab = ref<'opening' | 'adjustment'>('opening')
const appliedSearch = ref(props.externalQuery?.trim() ?? '')
const page = ref(1)
const loading = ref(false)
const error = ref('')
const refresh = ref(0)
const openings = shallowRef<OpeningPayable[]>([])
const adjustments = shallowRef<PayableAdjustment[]>([])
const total = ref(0)

const statusText: Record<string, string> = {
  WAITING_PAYMENT: '待付款',
  PARTIALLY_PAID: '部分已付',
  PAID: '已结清',
  PREPAYMENT: '期初预付',
  VOID: '已作废',
}

function reload() {
  refresh.value++
}
defineExpose({ reload })

watch(() => props.externalQuery, val => {
  if (val !== undefined) {
    appliedSearch.value = val.trim()
    page.value = 1
    refresh.value++
  }
})
watch(() => props.externalSubTab, val => {
  if (val) {
    subTab.value = val
    page.value = 1
  }
}, { immediate: true })

async function handleVoid(row: OpeningPayable | PayableAdjustment, kind: 'opening' | 'adjustment') {
  const label = kind === 'opening' ? '期初记录' : '调账单'
  try {
    const { value } = await ElMessageBox.prompt('请输入作废原因：', `作废${label} ${row.number}`, {
      confirmButtonText: '确认作废', cancelButtonText: '取消', inputPattern: /\S+/, inputErrorMessage: '请填写作废原因',
    })
    await (kind === 'opening' ? voidOpeningPayable : voidPayableAdjustment)(row.id, value.trim(), row.etag)
    ElMessage.success(`${label}已作废。`)
    refresh.value++
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') ElMessage.error(ledgerRequestError(cause, '作废失败。'))
  }
}

watch([subTab, page, appliedSearch, refresh], async ([tab, p, q], _, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  loading.value = true
  error.value = ''
  try {
    if (tab === 'opening') {
      const res = await listOpeningPayables({ page: p, q: q || undefined, party_type: props.partyType }, controller.signal)
      if (!controller.signal.aborted) {
        openings.value = res.data
        total.value = res.meta.total
      }
    } else {
      const res = await listPayableAdjustments({ page: p, q: q || undefined, party_type: props.partyType }, controller.signal)
      if (!controller.signal.aborted) {
        adjustments.value = res.data
        total.value = res.meta.total
      }
    }
  } catch (cause) {
    if (!controller.signal.aborted) error.value = ledgerRequestError(cause, '加载失败，请重试。')
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <section class="erp-list-data opening-adj-panel">
    <el-alert v-if="error" type="error" :closable="false" :title="error" />
    <div v-else v-loading="loading" class="erp-list-table-frame">
      <el-table v-if="subTab === 'opening'" :data="openings" row-key="id" height="100%">
        <template #empty><div v-if="!loading && appliedSearch">没有匹配的期初记录 <el-button link @click="emit('clearSearch')">清除筛选</el-button></div><span v-else>暂未切入期初余额记录</span></template>
        <el-table-column prop="number" label="单号" width="145" />
        <el-table-column prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
        <el-table-column prop="direction_display" label="方向" width="100" />
        <el-table-column prop="cut_off_date" label="切账日" width="112" />
        <el-table-column label="期初金额（元）" width="132" align="right"><template #default="{ row }">{{ ledgerMoney(row.amount) }}</template></el-table-column>
        <el-table-column label="已付/已抵" width="120" align="right"><template #default="{ row }">{{ ledgerMoney(row.paid_amount) }}</template></el-table-column>
        <el-table-column label="剩余未付" width="120" align="right"><template #default="{ row }">{{ ledgerMoney(row.remaining_amount) }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }">{{ statusText[row.payment_status] || row.status_display }}</template></el-table-column>
        <el-table-column prop="source_code" label="原表号" width="85" />
        <el-table-column prop="note" label="备注" min-width="160" show-overflow-tooltip />
        <el-table-column v-if="canVoid" label="操作" width="86" align="center">
          <template #default="{ row }">
            <el-button v-if="row.status === 'ACTIVE'" link type="danger" @click="handleVoid(row, 'opening')">作废</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-table v-else :data="adjustments" row-key="id" height="100%">
        <template #empty><div v-if="!loading && appliedSearch">没有匹配的调账 / 扣款记录 <el-button link @click="emit('clearSearch')">清除筛选</el-button></div><span v-else>暂无调账 / 扣款记录</span></template>
        <el-table-column prop="number" label="调账单号" width="145" />
        <el-table-column prop="party_name" label="往来单位" min-width="180" show-overflow-tooltip />
        <el-table-column prop="business_date" label="业务日期" width="112" />
        <el-table-column prop="reason_kind_display" label="类型" width="120" />
        <el-table-column label="金额（元）" width="130" align="right"><template #default="{ row }">{{ ledgerMoney(row.amount) }}</template></el-table-column>
        <el-table-column prop="reason" label="原因说明" min-width="200" show-overflow-tooltip />
        <el-table-column prop="status_display" label="状态" width="90" />
        <el-table-column prop="recorded_by_name" label="经办人" width="100" />
        <el-table-column v-if="canVoid" label="操作" width="86" align="center">
          <template #default="{ row }">
            <el-button v-if="row.status === 'ACTIVE'" link type="danger" @click="handleVoid(row, 'adjustment')">作废</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
    <footer v-if="total > 20" class="erp-list-footer">
      <span>共 {{ total }} 条</span>
      <el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="prev, pager, next" />
    </footer>
  </section>
</template>
