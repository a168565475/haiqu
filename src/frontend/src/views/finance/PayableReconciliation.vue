<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { listPayableReconciliation, resolvePayableReconciliation } from '@/api/financeManualPayables'
import type { PayableReconciliationRow } from '@/types/financeManualPayables'
import { ledgerRequestError } from './supplierLedgerDisplay'

const props = defineProps<{ id: string; source: 'manual' | 'warehouse' }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const canResolve = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.confirm_purchasepayable'))
const rows = ref<PayableReconciliationRow[]>([])
const selected = ref<PayableReconciliationRow>()
const choice = ref<'COVER' | 'INDEPENDENT'>('COVER')
const quantity = ref('')
const amount = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const refresh = ref(0)
watch(() => [props.id, props.source, refresh.value] as const, async ([id, source], _, cleanup) => {
  const request = new AbortController()
  cleanup(() => request.abort())
  error.value = ''; loading.value = true; rows.value = []; selected.value = undefined
  try { rows.value = await listPayableReconciliation(id, source, request.signal) }
  catch (e) { if (!request.signal.aborted) error.value = ledgerRequestError(e, '收货核对加载失败') }
  finally { if (!request.signal.aborted) loading.value = false }
}, { immediate: true })
function select(row: PayableReconciliationRow) {
  selected.value = row
  choice.value = row.decision || 'COVER'
  quantity.value = row.quantity ?? ''
  amount.value = row.amount ?? ''
  error.value = ''
}
async function save() {
  const row = selected.value
  if (!row || saving.value) return
  if (choice.value === 'COVER' && (!quantity.value.trim() || !amount.value.trim())) {
    error.value = '请填写这两行重合的数量和货款。'
    return
  }
  error.value = ''; saving.value = true
  try {
    await resolvePayableReconciliation(row, choice.value, quantity.value, amount.value, row.manual_etag)
    selected.value = undefined; refresh.value++; emit('changed'); ElMessage.success('已保存核对结果')
  } catch (e) { error.value = ledgerRequestError(e, '核对保存失败，请刷新后核对最新明细。') }
  finally { saving.value = false }
}
</script>

<template>
  <section v-loading="loading" class="payable-reconciliation">
    <el-alert v-if="error" type="error" :closable="false" :title="error">
      <el-button link :disabled="saving" @click="refresh++">重新读取</el-button>
    </el-alert>
    <el-table :data="rows" empty-text="未发现需要核对的收货行">
      <el-table-column label="财务手录" min-width="200">
        <template #default="{ row }">{{ row.manual_number }} · {{ row.manual_date }}<br>{{ row.manual_task_number }} {{ row.manual_item }} {{ row.manual_specification }} · {{ row.manual_quantity }} {{ row.manual_unit }} · {{ row.manual_amount ?? '待核价' }}<br>原单号 {{ row.manual_document_number || '—' }}</template>
      </el-table-column>
      <el-table-column label="仓库收货" min-width="200">
        <template #default="{ row }">{{ row.warehouse_inbound_number }} · {{ row.warehouse_date }}<br>{{ row.warehouse_task_number }} {{ row.warehouse_item }} {{ row.warehouse_specification }} · {{ row.warehouse_quantity ?? '—' }} {{ row.warehouse_unit }} · {{ row.warehouse_amount ?? '待核价' }}</template>
      </el-table-column>
      <el-table-column label="核对结果" min-width="135">
        <template #default="{ row }">
          <span v-if="row.decision === 'COVER'">同批 · {{ row.quantity }} {{ row.manual_unit }} / {{ row.amount }} 元</span>
          <span v-else-if="row.decision === 'INDEPENDENT'">不同业务</span>
          <span v-if="row.needs_review">{{ row.decision ? '来源有变化，需重核' : '待财务核对' }}</span>
          <div>{{ row.reason }}</div>
          <el-button v-if="canResolve && (row.manual_status !== 'CONFIRMED' || row.warehouse_status !== 'WAITING_PAYMENT')"
            link type="primary" :disabled="saving" @click="select(row)">{{ row.decision ? '重新核对' : '核对这两行' }}</el-button>
        </template>
      </el-table-column>
    </el-table>
    <form v-if="selected" class="reconcile-form" @submit.prevent="save">
      <strong>{{ selected.manual_item }} / {{ selected.warehouse_item }}</strong>
      <el-radio-group v-model="choice" :disabled="saving" aria-label="核对关系">
        <el-radio-button value="COVER">同一批收货</el-radio-button>
        <el-radio-button value="INDEPENDENT">不同业务</el-radio-button>
      </el-radio-group>
      <template v-if="choice === 'COVER'">
        <label>重合数量（{{ selected.manual_unit }}）<el-input v-model="quantity" :disabled="saving" inputmode="decimal" /></label>
        <label>重合货款（元）<el-input v-model="amount" :disabled="saving" inputmode="decimal" /></label>
      </template>
      <el-button native-type="submit" type="primary" :loading="saving">保存核对</el-button>
      <el-button :disabled="saving" @click="selected = undefined">取消</el-button>
    </form>
  </section>
</template>

<style scoped>
.reconcile-form { display: flex; align-items: end; gap: 12px; flex-wrap: wrap; padding-block: 12px; }
.reconcile-form label { width: 150px; }
</style>
