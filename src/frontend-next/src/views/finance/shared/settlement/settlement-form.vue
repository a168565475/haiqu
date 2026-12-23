<script setup lang="ts">
import type { SupplierSettlementDraft } from '@/types/financeSupplierLedger';
import type { SupplierPaymentApplicationContext } from '@/types/financeSupplierPayments';
import OffsetForm from './offset-form.vue';
import PaymentForm from './payment-form.vue';

/** 按单据种类打开登记付款或抵账窗口 */
defineProps<{
  draft: SupplierSettlementDraft;
  initialParty?: string;
  standalone?: boolean;
  application?: SupplierPaymentApplicationContext;
}>();
const emit = defineEmits<{ close: []; saved: [] }>();
</script>

<template>
  <PaymentForm
    v-if="draft.kind === 'payments'"
    :previous="draft.previous"
    :initial-party="initialParty"
    :standalone="standalone"
    :application="application"
    @close="emit('close')"
    @saved="emit('saved')"
  />
  <OffsetForm
    v-else
    :previous="draft.previous"
    :initial-party="initialParty"
    @close="emit('close')"
    @saved="emit('saved')"
  />
</template>
