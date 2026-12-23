<script setup lang="ts">
import { ref } from 'vue';
import type { FinanceAccount } from '@/types/financeAccounts';
import type { ReceiptAccountDraft } from '@/types/financeReceipts';
import AccountPicker from './account-picker.vue';

/** 到账明细：每个收款账户一行，填实际到账、手续费和到账日期 */
const props = defineProps<{
  modelValue: ReceiptAccountDraft[];
  disabled?: boolean;
  deposit?: boolean;
  fieldErrors?: Record<string, string>;
}>();
const emit = defineEmits<{ 'update:modelValue': [value: ReceiptAccountDraft[]] }>();

const picker = ref(false);
/** 正在更换账户的那一行；为空表示新增一行 */
const replacing = ref('');

const fieldError = (index: number, field: string) => props.fieldErrors?.[`account_lines.${index}.${field}`] || '';
const accountError = (index: number) =>
  fieldError(index, 'account_id') ||
  fieldError(index, 'account_etag') ||
  props.fieldErrors?.[`account_lines.${index}`] ||
  '';

function open(key = '') {
  replacing.value = key;
  picker.value = true;
}

function select(account: FinanceAccount) {
  if (props.disabled) return;
  const chosen = { account, account_id: account.id, account_etag: account.etag };
  if (replacing.value) {
    emit(
      'update:modelValue',
      props.modelValue.map(line => (line.key === replacing.value ? { ...line, ...chosen } : line))
    );
  } else {
    const line = { key: crypto.randomUUID(), ...chosen, cash_amount: '', fee_amount: '0.00', received_on: '' };
    emit('update:modelValue', [...props.modelValue, line]);
  }
  picker.value = false;
}

function change(index: number, value: Partial<ReceiptAccountDraft>) {
  emit(
    'update:modelValue',
    props.modelValue.map((line, position) => (position === index ? { ...line, ...value } : line))
  );
}

const remove = (key: string) =>
  emit(
    'update:modelValue',
    props.modelValue.filter(item => item.key !== key)
  );
</script>

<template>
  <section class="flex-col gap-8px">
    <header class="flex-y-center gap-12px">
      <h3 class="text-14px font-600">到账明细</h3>
      <span class="text-secondary">
        {{ deposit ? '订金金额与实际到账同步。' : '实际到账用于核销，手续费单独记录。' }}
      </span>
      <ElButton class="ml-auto" type="primary" plain :disabled="disabled" @click="open()">添加账户</ElButton>
    </header>
    <p v-if="!modelValue.length" class="border-1 border-line rounded-6px border-dashed p-12px text-secondary">
      尚未添加到账账户
    </p>
    <p v-if="fieldErrors?.account_lines" class="text-danger" role="alert">{{ fieldErrors.account_lines }}</p>
    <div
      v-for="(line, index) in modelValue"
      :key="line.key"
      class="account-entry border-1 border-line rounded-6px border-solid px-12px pt-10px"
    >
      <div class="mb-8px flex items-start gap-12px">
        <div class="min-w-0 flex-1 leading-20px">
          <strong class="font-600">{{ line.account.name }}</strong>
          <span class="ml-8px select-text break-all tabular-nums">{{ line.account.account_number }}</span>
          <span class="block text-12px text-secondary">
            {{ line.account.account_type }} · {{ line.account.category }} · {{ line.account.code }} ·
            {{ line.account.currency_code }}
          </span>
        </div>
        <ElButton link type="primary" :disabled="disabled" @click="open(line.key)">更换账户</ElButton>
        <ElButton link type="danger" :disabled="disabled" @click="remove(line.key)">移除</ElButton>
      </div>
      <p v-if="accountError(index)" class="mb-8px text-danger" role="alert">{{ accountError(index) }}</p>
      <div class="account-entry-fields">
        <ElFormItem
          :label="deposit ? '实际到账 / 订金（元）' : '实际到账（元）'"
          required
          :error="fieldError(index, 'cash_amount')"
        >
          <ElInput
            :model-value="line.cash_amount"
            :aria-label="`第${index + 1}行实际到账`"
            :aria-invalid="Boolean(fieldError(index, 'cash_amount'))"
            inputmode="decimal"
            maxlength="23"
            :disabled="disabled"
            @update:model-value="change(index, { cash_amount: $event || '' })"
          />
        </ElFormItem>
        <ElFormItem label="手续费（元）" :error="fieldError(index, 'fee_amount')">
          <ElInput
            :model-value="line.fee_amount"
            :aria-label="`第${index + 1}行手续费`"
            :aria-invalid="Boolean(fieldError(index, 'fee_amount'))"
            inputmode="decimal"
            maxlength="23"
            :disabled="disabled"
            @update:model-value="change(index, { fee_amount: $event || '' })"
          />
        </ElFormItem>
        <ElFormItem label="到账日期" required :error="fieldError(index, 'received_on')">
          <ElDatePicker
            :model-value="line.received_on"
            :aria-label="`第${index + 1}行到账日期`"
            type="date"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            :disabled="disabled"
            @update:model-value="change(index, { received_on: $event || '' })"
          />
        </ElFormItem>
      </div>
    </div>
    <AccountPicker v-model="picker" @select="select" />
  </section>
</template>

<style scoped lang="scss">
.account-entry-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 180px));
  gap: 0 16px;

  :deep(.el-date-editor.el-input) {
    width: 100%;
  }
}
</style>
