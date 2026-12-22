<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { manualOptions } from '@/api/financeManualPayables'
import { createPayableAdjustment } from '@/api/financeOpeningAdjustments'
import type { ManualPayableOptions } from '@/types/financeManualPayables'
import { adjustmentReasonLabels, type AdjustmentReasonKind } from '@/types/financeOpeningAdjustments'
import { ledgerRequestError, ledgerToday } from './supplierLedgerDisplay'

const props = defineProps<{
  visible: boolean
  defaultPartyType?: 'SUPPLIER' | 'FACTORY'
  defaultPartyId?: string
}>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'saved'): void }>()

const options = ref<ManualPayableOptions>({ suppliers: [], factories: [] })
const loadingOptions = ref(false)
const saving = ref(false)
const form = reactive({
  partyType: (props.defaultPartyType ?? 'SUPPLIER') as 'SUPPLIER' | 'FACTORY',
  partyId: props.defaultPartyId ?? '',
  businessDate: ledgerToday(),
  reasonKind: 'DEDUCTION' as AdjustmentReasonKind,
  amount: '',
  reason: '',
})

const partyList = computed(() => form.partyType === 'FACTORY' ? options.value.factories : options.value.suppliers)

watch(() => props.visible, async open => {
  if (!open) return
  form.partyType = props.defaultPartyType ?? 'SUPPLIER'
  form.partyId = props.defaultPartyId ?? ''
  form.businessDate = ledgerToday()
  form.reasonKind = 'DEDUCTION'
  form.amount = ''
  form.reason = ''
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

async function submit() {
  const num = Number(form.amount)
  if (!form.partyId) {
    ElMessage.warning('请选择往来单位。')
    return
  }
  if (!Number.isFinite(num) || num === 0) {
    ElMessage.warning('请输入非零调账金额（扣款填负数，补差填正数）。')
    return
  }
  if (!form.reason.trim()) {
    ElMessage.warning('请填写调账或扣款原因。')
    return
  }
  saving.value = true
  try {
    await createPayableAdjustment({
      supplier_id: form.partyType === 'SUPPLIER' ? form.partyId : null,
      factory_id: form.partyType === 'FACTORY' ? form.partyId : null,
      business_date: form.businessDate,
      amount: num.toFixed(2),
      reason_kind: form.reasonKind,
      reason: form.reason.trim(),
    })
    ElMessage.success('调账单已登记并计入往来余额。')
    emit('saved')
    emit('close')
  } catch (cause) {
    ElMessage.error(ledgerRequestError(cause, '调账登记失败。'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AppWindowDialog :model-value="visible" title="登记月结调账 / 扣款" width="520px" @update:model-value="v => !v && emit('close')">
    <el-form label-width="96px" class="adj-form">
      <el-form-item v-if="!defaultPartyType" label="单位类型">
        <el-radio-group v-model="form.partyType" @change="form.partyId = ''">
          <el-radio-button value="SUPPLIER">材料供应商</el-radio-button>
          <el-radio-button value="FACTORY">外发加工厂</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="往来单位" required>
        <el-select v-model="form.partyId" filterable :loading="loadingOptions" placeholder="输入关键词搜索往来单位" style="width: 100%">
          <el-option v-for="item in partyList" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="业务日期" required>
        <el-date-picker v-model="form.businessDate" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
      </el-form-item>
      <el-form-item label="调账类型" required>
        <el-select v-model="form.reasonKind" style="width: 100%">
          <el-option v-for="(label, key) in adjustmentReasonLabels" :key="key" :label="label" :value="key" />
        </el-select>
      </el-form-item>
      <el-form-item label="金额（元）" required>
        <el-input v-model="form.amount" placeholder="扣款/抹零填负数（如 -100），补差填正数" />
      </el-form-item>
      <el-form-item label="调账原因" required>
        <el-input v-model="form.reason" type="textarea" :rows="3" maxlength="500" placeholder="说明扣款或补差依据" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">确认登记</el-button>
    </template>
  </AppWindowDialog>
</template>
