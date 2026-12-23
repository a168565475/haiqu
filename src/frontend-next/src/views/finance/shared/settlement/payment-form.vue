<script setup lang="ts">
import { ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { ledgerMoney, optionKey, optionLabel } from '../../supplierLedgerDisplay';
import FactGrid from '../fact-grid.vue';
import { usePaymentForm } from './use-payment-form';
import type { PaymentFormProps } from './use-payment-form';

/** 登记付款窗口：往来明细和供应商付款两页共用 */
const props = defineProps<PaymentFormProps>();
const emit = defineEmits<{ close: []; saved: [] }>();

const {
  busy,
  uncertain,
  refreshRequired,
  error,
  save,
  selectedParty,
  paymentForm,
  autoOffset,
  suppliers,
  accounts,
  loadingOptions,
  ready,
  loadOptions
} = usePaymentForm(props, () => emit('saved'));

const partySelect = ref<SelectInstance>();
const accountSelect = ref<SelectInstance>();
useGuidedFields(
  [
    { select: () => partySelect.value, filled: () => Boolean(selectedParty.value) },
    { select: () => accountSelect.value, filled: () => Boolean(paymentForm.account_id) }
  ],
  () => ready.value
);
useUnsavedChanges(
  () => [selectedParty.value, paymentForm],
  () => ready.value
);

function close() {
  if (!busy.value && !uncertain.value) emit('close');
}
</script>

<template>
  <AppWindowDialog
    model-value
    title="登记付款"
    :width="960"
    :min-width="290"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="close"
  >
    <ElForm
      id="supplier-payment-form"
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
      <template v-if="application">
        <FactGrid
          class="bg-surface-subtle rounded-8px p-12px"
          :facts="[
            { label: '申请单号', value: application.number },
            { label: '申请剩余金额', value: ledgerMoney(application.remaining_amount) }
          ]"
        />
        <ElCheckbox v-model="autoOffset">提交实付后自动抵账，立即扣减对应应付单欠款</ElCheckbox>
      </template>
      <div class="payment-fields">
        <ElFormItem label="往来单位" required>
          <ElSelect
            ref="partySelect"
            v-model="selectedParty"
            placeholder="选择供应商或加工厂"
            aria-label="供应商"
            :disabled="Boolean(application)"
            filterable
            :no-data-text="standalone ? '暂无可选往来单位' : '暂无可付款的往来单位'"
          >
            <ElOption
              v-for="item in suppliers"
              :key="optionKey(item)"
              :value="optionKey(item)"
              :label="optionLabel(item)"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="公司付款账户" required>
          <ElSelect
            ref="accountSelect"
            v-model="paymentForm.account_id"
            filterable
            placeholder="选择公司账户"
            aria-label="公司付款账户"
          >
            <ElOption v-for="item in accounts" :key="item.id" :label="`${item.name} · ${item.code}`" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="款项性质" required>
          <ElSelect v-model="paymentForm.nature" aria-label="款项性质" :disabled="Boolean(application)">
            <ElOption label="货款" value="GOODS" />
            <ElOption label="预付款" value="PREPAYMENT" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="实际付款日期" required>
          <ElDatePicker v-model="paymentForm.paid_on" type="date" value-format="YYYY-MM-DD" aria-label="实际付款日期" />
        </ElFormItem>
        <ElFormItem label="收款人" required>
          <ElInput v-model="paymentForm.payee" maxlength="255" aria-label="收款人" />
        </ElFormItem>
        <ElFormItem label="实付金额（元）" required>
          <ElInput v-model="paymentForm.amount" inputmode="decimal" aria-label="实付金额" />
        </ElFormItem>
        <ElFormItem label="付款凭证编号" class="is-double" required>
          <ElInput
            v-model="paymentForm.voucher"
            maxlength="255"
            aria-label="付款凭证编号"
            placeholder="银行回单号或签收凭证标识"
          />
        </ElFormItem>
      </div>
    </ElForm>
    <template #footer>
      <ElButton :disabled="busy || uncertain" @click="close">取消</ElButton>
      <ElButton
        type="primary"
        native-type="submit"
        form="supplier-payment-form"
        :loading="busy"
        :disabled="loadingOptions || refreshRequired"
      >
        {{ uncertain ? '重试原提交' : '保存' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.payment-fields {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0 16px;

  .is-double {
    grid-column: span 2;
  }

  :deep(.el-date-editor) {
    width: 100%;
  }

  @media (width <= 900px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
