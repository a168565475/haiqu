<script setup lang="ts">
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { manualOptions } from '@/api/financeManualPayables'
import { createSupplierInvoice, listSupplierInvoices, voidSupplierInvoice } from '@/api/financeSupplierInvoices'
import { useAuthStore } from '@/stores/auth'
import type { ManualPayableOptions } from '@/types/financeManualPayables'
import type { SupplierInvoice, SupplierInvoiceRecordKind } from '@/types/financeSupplierInvoices'
import { ledgerMoney, ledgerRequestError, ledgerToday } from './supplierLedgerDisplay'

const props = defineProps<{ visible: boolean }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved'): void }>()

const options = ref<ManualPayableOptions>({ suppliers: [], factories: [] })
const loadingOptions = ref(false)
const saving = ref(false)
const form = reactive({
  partyType: 'SUPPLIER' as 'SUPPLIER' | 'FACTORY',
  partyId: '',
  recordKind: 'INVOICE' as SupplierInvoiceRecordKind,
  invoiceDate: ledgerToday(),
  invoiceNumber: '',
  amount: '',
  taxRate: '',
  note: '',
})

const partyList = computed(() => form.partyType === 'FACTORY' ? options.value.factories : options.value.suppliers)

watch(() => props.visible, async open => {
  if (!open) return
  form.partyId = ''
  form.recordKind = 'INVOICE'
  form.invoiceDate = ledgerToday()
  form.invoiceNumber = ''
  form.amount = ''
  form.taxRate = ''
  form.note = ''
  if (!options.value.suppliers.length && !options.value.factories.length) {
    loadingOptions.value = true
    try {
      options.value = await manualOptions()
    } catch (cause) {
      ElMessage.error(ledgerRequestError(cause, '加载往来单位失败。'))
    } finally {
      loadingOptions.value = false
    }
  }
}, { immediate: true })

const auth = useAuthStore()
const canVoid = computed(() => auth.user?.is_superuser || auth.hasPermission('finance.confirm_purchasepayable'))
const invoices = shallowRef<SupplierInvoice[]>([])
const invoiceTotal = ref(0)
const invoicePage = ref(1)
const invoiceError = ref('')
const refresh = ref(0)
watch(() => form.partyId, () => { invoicePage.value = 1 }, { flush: 'sync' })
watch(() => [props.visible, form.partyId, invoicePage.value, refresh.value] as const, async ([visible, id, page], _, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  invoices.value = []
  invoiceTotal.value = 0
  invoiceError.value = ''
  if (!visible || !id) return
  try {
    const result = await listSupplierInvoices({ page, ...(form.partyType === 'FACTORY' ? { factory_id: id } : { supplier_id: id }) }, controller.signal)
    if (controller.signal.aborted) return
    invoices.value = result.data
    invoiceTotal.value = result.meta.total
  } catch (cause) {
    if (!controller.signal.aborted) invoiceError.value = ledgerRequestError(cause, '已登记发票加载失败。')
  }
})

async function voidInvoice(row: SupplierInvoice) {
  try {
    const { value } = await ElMessageBox.prompt('请输入作废原因：', `作废收票记录 ${row.number}`, {
      confirmButtonText: '确认作废', cancelButtonText: '取消', inputPattern: /\S+/, inputErrorMessage: '请填写作废原因',
    })
    await voidSupplierInvoice(row.id, value.trim(), row.etag)
    ElMessage.success('收票记录已作废。')
    refresh.value++
    emit('saved')
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') ElMessage.error(ledgerRequestError(cause, '作废失败。'))
  }
}

async function submit() {
  const num = Number(form.amount)
  if (!form.partyId) { ElMessage.warning('请选择往来单位。'); return }
  if (!Number.isFinite(num) || num <= 0) { ElMessage.warning('请输入大于 0 的发票金额。'); return }
  saving.value = true
  try {
    await createSupplierInvoice({
      supplier_id: form.partyType === 'SUPPLIER' ? form.partyId : null,
      factory_id: form.partyType === 'FACTORY' ? form.partyId : null,
      record_kind: form.recordKind,
      invoice_date: form.invoiceDate,
      invoice_number: form.invoiceNumber.trim(),
      amount: num.toFixed(2),
      tax_rate: form.taxRate.trim() || null,
      note: form.note.trim(),
    })
    ElMessage.success(form.recordKind === 'INVOICE' ? '收票已登记，欠票余额已更新。' : '期初欠票已登记。')
    emit('saved')
    emit('close')
  } catch (cause) {
    ElMessage.error(ledgerRequestError(cause, '发票登记失败。'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AppWindowDialog :model-value="visible" title="供应商收票登记" width="640px" @update:model-value="v => !v && emit('close')">
    <el-form label-width="92px">
      <el-form-item label="单位类型">
        <el-radio-group v-model="form.partyType" @change="form.partyId = ''">
          <el-radio-button value="SUPPLIER">材料商</el-radio-button>
          <el-radio-button value="FACTORY">加工厂</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="往来单位" required>
        <el-select v-model="form.partyId" filterable :loading="loadingOptions" placeholder="输入名称搜索往来单位" style="width: 100%">
          <el-option v-for="item in partyList" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="登记类型">
        <el-radio-group v-model="form.recordKind">
          <el-radio-button value="INVOICE">收票登记（减少欠票）</el-radio-button>
          <el-radio-button value="OPENING_PENDING">期初欠票</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="开票日期" required>
        <el-date-picker v-model="form.invoiceDate" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
      </el-form-item>
      <el-form-item label="发票号码">
        <el-input v-model="form.invoiceNumber" placeholder="选填（可填多张或尾号）" />
      </el-form-item>
      <el-form-item label="金额（元）" required>
        <el-input v-model="form.amount" placeholder="请输入发票含税金额" />
      </el-form-item>
      <el-form-item label="税率（%）">
        <el-input v-model="form.taxRate" placeholder="选填，如 13 / 3 / 1" />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.note" type="textarea" :rows="2" maxlength="500" placeholder="选填" />
      </el-form-item>
    </el-form>
    <el-alert v-if="invoiceError" type="error" :closable="false" :title="invoiceError"><el-button link @click="refresh++">重试</el-button></el-alert>
    <section v-else-if="form.partyId" aria-label="该单位已登记发票">
      <el-table :data="invoices" row-key="id" max-height="220" empty-text="该单位暂无收票记录">
        <el-table-column prop="invoice_date" label="开票日期" width="104" />
        <el-table-column prop="record_kind_display" label="类型" width="96" show-overflow-tooltip />
        <el-table-column prop="invoice_number" label="发票号码" min-width="110" show-overflow-tooltip />
        <el-table-column label="金额（元）" width="116" align="right"><template #default="{ row }">{{ ledgerMoney(row.amount) }}</template></el-table-column>
        <el-table-column label="操作" width="76" align="center"><template #default="{ row }">
          <el-button v-if="canVoid && row.status === 'ACTIVE'" link type="danger" @click="voidInvoice(row)">作废</el-button>
          <span v-else>{{ row.status_display }}</span>
        </template></el-table-column>
      </el-table>
      <el-pagination v-if="invoiceTotal > 20" v-model:current-page="invoicePage" :page-size="20" :total="invoiceTotal" layout="prev, pager, next" />
    </section>
    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">确认登记</el-button>
    </template>
  </AppWindowDialog>
</template>
