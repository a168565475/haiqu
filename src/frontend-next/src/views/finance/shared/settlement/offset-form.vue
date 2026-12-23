<script setup lang="ts">
import { computed, ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { ledgerMoney } from '../../supplierLedgerDisplay';
import FactGrid from '../fact-grid.vue';
import { useOffsetForm } from './use-offset-form';
import type { OffsetFormProps } from './use-offset-form';

/** 抵账窗口：上面选付款单，下面把金额分到各张应付 */
const props = defineProps<OffsetFormProps>();
const emit = defineEmits<{ close: []; saved: [] }>();

const {
  busy,
  uncertain,
  refreshRequired,
  error,
  save,
  offsetDay,
  paymentId,
  payments,
  payment,
  payables,
  allocations,
  allocatedText,
  loadingOptions,
  loadingPayables,
  ready,
  loadOptions
} = useOffsetForm(props, () => emit('saved'));

const paymentSelect = ref<SelectInstance>();
useGuidedFields(
  [{ select: () => paymentSelect.value, filled: () => Boolean(paymentId.value) }],
  () => ready.value && payments.value.length > 0
);
useUnsavedChanges(
  () => [paymentId.value, offsetDay.value, allocations.value],
  () => ready.value && !loadingPayables.value
);

const isFactory = computed(() => payment.value?.party_type === 'FACTORY');
const facts = computed(() => {
  const value = payment.value;
  if (!value) return [];
  return [
    { label: isFactory.value ? '加工厂' : '供应商', value: value.supplier_name },
    { label: '款项性质', value: value.nature_display },
    { label: '可用金额', value: ledgerMoney(value.available_amount) },
    { label: '本次抵账', value: allocatedText.value }
  ];
});

function close() {
  if (!busy.value && !uncertain.value) emit('close');
}
</script>

<template>
  <AppWindowDialog
    model-value
    title="抵账"
    :width="1040"
    :min-width="290"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="close"
  >
    <ElForm
      id="supplier-offset-form"
      v-loading="loadingOptions"
      class="flex-col gap-12px"
      label-position="top"
      :disabled="busy || uncertain"
      @submit.prevent="save"
    >
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton v-if="refreshRequired" link type="primary" @click="loadOptions">刷新选项</ElButton>
      </ElAlert>
      <p v-if="previous">
        <span class="text-secondary">原单号</span>
        <strong class="ml-8px font-600">{{ previous.number }}</strong>
      </p>
      <div class="flex flex-wrap gap-16px">
        <ElFormItem class="w-360px !mb-0" label="付款单号" required>
          <ElSelect
            ref="paymentSelect"
            v-model="paymentId"
            filterable
            placeholder="选择有可用金额的付款单"
            aria-label="付款单号"
          >
            <ElOption
              v-for="item in payments"
              :key="item.id"
              :value="item.id"
              :label="`${item.number} · ${item.supplier_name}`"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem class="!mb-0" label="抵账日期" required>
          <ElDatePicker v-model="offsetDay" type="date" value-format="YYYY-MM-DD" aria-label="抵账日期" />
        </ElFormItem>
      </div>
      <template v-if="payment">
        <FactGrid class="bg-surface-subtle rounded-8px p-12px" :facts="facts" />
        <ElTable
          v-loading="loadingPayables"
          :data="payables"
          row-key="id"
          max-height="400"
          empty-text="暂无可抵账的应付"
          aria-label="应付分配"
        >
          <ElTableColumn prop="number" label="应付单号" min-width="190" show-overflow-tooltip />
          <ElTableColumn prop="inbound_date" :label="isFactory ? '业务日期' : '入库日期'" width="112" />
          <ElTableColumn prop="confirmed_date" label="财务确认日期" width="120" />
          <ElTableColumn label="应付金额" width="120" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="未抵金额" width="120" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.available_amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="本次抵账金额" width="136" align="right">
            <template #default="{ row }">
              <ElInput
                v-model="allocations[row.id]"
                class="max-w-112px"
                inputmode="decimal"
                :aria-label="`${row.number} 本次抵账金额`"
              />
            </template>
          </ElTableColumn>
        </ElTable>
      </template>
    </ElForm>
    <template #footer>
      <ElButton :disabled="busy || uncertain" @click="close">取消</ElButton>
      <ElButton
        type="primary"
        native-type="submit"
        form="supplier-offset-form"
        :loading="busy"
        :disabled="loadingOptions || loadingPayables || refreshRequired"
      >
        {{ uncertain ? '重试原提交' : '保存' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
