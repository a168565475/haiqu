<script setup lang="ts">
import { computed } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { SupplierSettlementDraft, SupplierSettlementKind } from '@/types/financeSupplierLedger';
import { ledgerMoney, payableRoute } from '../../supplierLedgerDisplay';
import FactGrid from '../fact-grid.vue';
import type { GridFact } from '../fact-grid.vue';
import { useSettlementDetail } from './use-settlement-detail';
import type { SettlementDetailProps } from './use-settlement-detail';

/** 付款单、抵账单详情：可更正，更正后可重新登记 */
const props = defineProps<SettlementDetailProps>();
const emit = defineEmits<{
  close: [];
  changed: [];
  reopen: [kind: SupplierSettlementKind, id: string];
  replace: [draft: SupplierSettlementDraft];
  application: [id: string];
}>();

const {
  document,
  payment,
  offset,
  loading,
  busy,
  error,
  editing,
  reason,
  canCorrect,
  canReplace,
  canViewPayable,
  reload,
  correct
} = useSettlementDetail(props, () => emit('changed'));
useUnsavedChanges(() => (editing.value ? reason.value : ''));

const kindLabel = computed(() => (props.kind === 'payments' ? '付款单' : '抵账单'));
const isFactory = computed(
  () => payment.value?.party_type === 'FACTORY' || offset.value?.allocations[0]?.payable_kind === 'OUTSOURCE'
);

const paymentFacts = computed((): GridFact[] => {
  const value = payment.value;
  if (!value) return [];
  const { application_id: applicationId } = value;
  return [
    { label: '款项性质', value: value.nature_display },
    { label: '公司付款账户', value: value.account_name },
    { label: '收款人', value: value.payee },
    { label: '付款凭证编号', value: value.voucher },
    { label: '实付金额（元）', value: ledgerMoney(value.amount) },
    ...(applicationId
      ? [{ label: '关联付款申请', value: value.application_number, open: () => emit('application', applicationId) }]
      : []),
    ...(value.status === 'ACTIVE' ? [{ label: '可用金额（元）', value: ledgerMoney(value.available_amount) }] : [])
  ];
});

const correctionFacts = computed((): GridFact[] => {
  const value = document.value;
  if (!value) return [];
  const { replaces_id: replacesId, replacement_id: replacementId } = value;
  return [
    ...(value.voided_at
      ? [
          { label: '更正时间', value: formatDateTime(value.voided_at) },
          { label: '更正经办人', value: value.voided_by_name },
          { label: '更正原因', value: value.void_reason, wide: true }
        ]
      : []),
    ...(replacesId
      ? [{ label: '原单号', value: value.replaces_number, open: () => emit('reopen', props.kind, replacesId) }]
      : []),
    ...(replacementId
      ? [
          {
            label: '重新登记单号',
            value: value.replacement_number,
            open: () => emit('reopen', props.kind, replacementId)
          }
        ]
      : [])
  ];
});

const facts = computed((): GridFact[] => {
  const value = document.value;
  if (!value) return [];
  const paid = offset.value;
  return [
    { label: isFactory.value ? '加工厂' : '供应商', value: value.supplier_name },
    { label: props.standalone ? '实际付款日期' : '业务日期', value: value.business_date },
    { label: '状态', value: value.status_display },
    { label: '经办人', value: value.recorded_by_name },
    ...paymentFacts.value,
    ...(paid
      ? [{ label: '付款单号', value: paid.payment_number, open: () => emit('reopen', 'payments', paid.payment_id) }]
      : []),
    ...correctionFacts.value
  ];
});

function replace() {
  if (payment.value) emit('replace', { kind: 'payments', previous: payment.value });
  else if (offset.value) emit('replace', { kind: 'offsets', previous: offset.value });
}
</script>

<template>
  <AppWindowDialog
    model-value
    :title="document ? `${kindLabel} ${document.number}` : kindLabel"
    :width="760"
    :min-width="290"
    :minimizable="false"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    @update:model-value="emit('close')"
  >
    <section v-loading="loading" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false">
        <ElButton link type="primary" :disabled="busy" @click="reload">刷新单据</ElButton>
      </ElAlert>
      <FactGrid v-if="document" :facts="facts" />
      <ElTable v-if="offset" :data="offset.allocations" row-key="payable_id" max-height="360">
        <ElTableColumn label="应付单号" min-width="190" show-overflow-tooltip>
          <template #default="{ row }">
            <RouterLink
              v-if="canViewPayable(row.payable_kind)"
              class="payable-link"
              :to="payableRoute(row.payable_kind, row.payable_id)"
              @click="emit('close')"
            >
              {{ row.payable_number }}
            </RouterLink>
            <span v-else>{{ row.payable_number }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="本次抵账金额" width="160" align="right">
          <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
        </ElTableColumn>
      </ElTable>
      <ElForm v-if="editing" id="supplier-settlement-correction" label-position="top" @submit.prevent="correct">
        <ElFormItem label="更正原因" required>
          <ElInput v-model="reason" :disabled="busy" maxlength="500" aria-label="更正原因" />
        </ElFormItem>
      </ElForm>
    </section>
    <template #footer>
      <ElButton :disabled="busy" @click="emit('close')">关闭</ElButton>
      <ElButton v-if="canReplace" type="primary" @click="replace">
        {{ kind === 'payments' ? '重新登记' : '重新抵账' }}
      </ElButton>
      <ElButton v-if="canCorrect && !editing" @click="editing = true">更正</ElButton>
      <ElButton v-if="editing" type="danger" native-type="submit" :loading="busy" form="supplier-settlement-correction">
        确认更正
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.payable-link {
  color: var(--erp-color-selected-text);
}
</style>
