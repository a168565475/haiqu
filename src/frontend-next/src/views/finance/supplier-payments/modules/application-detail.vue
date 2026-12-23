<script setup lang="ts">
import { computed } from 'vue';
import { downloadSupplierPaymentApplication } from '@/api/financeSupplierPayments';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { SupplierPaymentApplicationContext } from '@/types/financeSupplierPayments';
import { useExcelExport } from '../../excelExport';
import FactGrid from '../../shared/fact-grid.vue';
import { ledgerMoney } from '../../supplierLedgerDisplay';
import { useApplicationDetail } from '../use-application-detail';

/** 付款申请详情：选款明细、已付款项，以及登记付款和撤回 */
const props = defineProps<{ applicationId: string }>();
const emit = defineEmits<{
  close: [];
  register: [application: SupplierPaymentApplicationContext];
  payment: [id: string];
  changed: [];
}>();

const { application, loading, busy, editing, reason, error, canWithdraw, canRegister, reload, withdraw } =
  useApplicationDetail(
    () => props.applicationId,
    () => emit('changed')
  );
useUnsavedChanges(() => (editing.value ? reason.value : ''));

const { exporting, exportExcel } = useExcelExport();
function exportApplication() {
  if (!application.value) return;
  const { applicationId } = props;
  exportExcel(() => downloadSupplierPaymentApplication(applicationId), `付款申请单-${application.value.number}.xlsx`);
}

const isFactory = computed(() => application.value?.party_type === 'FACTORY');
const facts = computed(() => {
  const row = application.value;
  if (!row) return [];
  return [
    { label: '申请单号', value: row.number },
    { label: '申请日期', value: row.applied_on },
    { label: isFactory.value ? '加工厂' : '供应商', value: row.supplier_name },
    { label: '收款抬头', value: row.payee },
    { label: '申请部门', value: row.department_name },
    { label: '经办人', value: row.recorded_by_name },
    { label: '申请金额', value: ledgerMoney(row.amount) },
    { label: '已付金额', value: ledgerMoney(row.paid_amount) },
    { label: '申请剩余金额', value: ledgerMoney(row.remaining_amount) },
    { label: '付款说明', value: row.note },
    ...(row.withdrawn_at
      ? [
          { label: '撤回时间', value: formatDateTime(row.withdrawn_at) },
          { label: '撤回原因', value: row.withdrawal_reason }
        ]
      : [])
  ];
});
</script>

<template>
  <AppWindowDialog
    model-value
    title="付款申请详情"
    :width="960"
    :min-width="360"
    :minimizable="false"
    :show-close="!busy"
    :close-on-press-escape="!busy"
    :close-on-click-modal="!busy"
    @update:model-value="emit('close')"
  >
    <div v-loading="loading" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false">
        <ElButton link type="primary" :disabled="busy" @click="reload">刷新单据</ElButton>
      </ElAlert>
      <template v-if="application">
        <FactGrid :facts="facts" />
        <ElTable :data="application.lines" row-key="payable_id" aria-label="申请选款明细" max-height="330">
          <ElTableColumn prop="month" label="货款月份" width="100" />
          <ElTableColumn
            prop="payable_number"
            :label="isFactory ? '外发应付单号' : '采购应付单号'"
            min-width="168"
            show-overflow-tooltip
          />
          <ElTableColumn prop="inbound_date" :label="isFactory ? '业务日期' : '入库日期'" width="112" />
          <ElTableColumn label="已确认应付金额" min-width="126" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.confirmed_amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="申请时已抵金额" min-width="126" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.offset_amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="本次申请金额" min-width="126" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
          </ElTableColumn>
          <ElTableColumn v-if="application.withdrawn_at" label="撤回金额" min-width="112" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.released_amount) }}</template>
          </ElTableColumn>
        </ElTable>
        <ElTable
          v-if="application.payments.length"
          :data="application.payments"
          row-key="id"
          aria-label="关联付款"
          max-height="260"
        >
          <ElTableColumn label="付款单号" min-width="195">
            <template #default="{ row }">
              <ElButton link type="primary" @click="emit('payment', row.id)">{{ row.number }}</ElButton>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="business_date" label="实际付款日期" min-width="130" />
          <ElTableColumn label="本申请对应实付金额" min-width="166" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
          </ElTableColumn>
        </ElTable>
        <ElForm
          v-if="editing"
          id="supplier-payment-application-withdraw"
          label-position="top"
          @submit.prevent="withdraw"
        >
          <ElFormItem label="撤回原因" required>
            <ElInput v-model="reason" maxlength="500" :disabled="busy" aria-label="撤回原因" />
          </ElFormItem>
        </ElForm>
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="busy" @click="emit('close')">关闭</ElButton>
      <ElButton v-if="application && !editing" :loading="exporting" :disabled="loading" @click="exportApplication">
        导出 Excel
      </ElButton>
      <ElButton v-if="canWithdraw && !editing" :disabled="loading" @click="editing = true">撤回未执行金额</ElButton>
      <ElButton
        v-if="canRegister && application && !editing"
        type="primary"
        :disabled="loading"
        @click="emit('register', application)"
      >
        登记付款
      </ElButton>
      <ElButton
        v-if="editing"
        type="danger"
        native-type="submit"
        :loading="busy"
        form="supplier-payment-application-withdraw"
      >
        确认撤回
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
