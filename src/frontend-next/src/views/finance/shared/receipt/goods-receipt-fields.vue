<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type {
  ReceiptAccountInput,
  ReceiptDepositAllocationInput,
  ReceiptDepositOption,
  ReceiptFile,
  ReceiptStatementContext
} from '@/types/financeReceipts';
import { moneyCents, moneyText, previewGoods, totalCents } from '../../goodsAmounts';
import AmountList from '../amount-list.vue';
import type { AmountRow } from '../amount-list.vue';
import GoodsDepositDialog from './goods-deposit-dialog.vue';

/** 登记货款的核销部分：订金抵扣、折让和本次核销结果 */
const props = defineProps<{
  statement: ReceiptStatementContext | null;
  accountLines: ReceiptAccountInput[];
  uploadIds: string[];
  depositAllocations: ReceiptDepositAllocationInput[];
  discountAmount: string;
  pureDeposit: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{
  'update:depositAllocations': [value: ReceiptDepositAllocationInput[]];
  'update:discountAmount': [value: string];
  'update:pureDeposit': [value: boolean];
  validity: [valid: boolean];
  summary: [value: { settledAmount: string; outstandingAfter: string }];
  preview: [receiptId: string, file: ReceiptFile];
  refresh: [];
}>();
defineSlots<{ accounts?: () => unknown; uploads?: () => unknown }>();

const picker = ref(false);
/** 还没动过时不先报错 */
const touched = ref(false);
const stale = ref(false);
const selectionEtag = ref('');
const selected = ref<ReceiptDepositOption[]>([]);

const current = computed(() =>
  selected.value.filter(row => props.depositAllocations.some(item => item.deposit_id === row.id))
);
const cash = computed(() => totalCents(props.accountLines.map(line => line.cash_amount)));
const fees = computed(() => totalCents(props.accountLines.map(line => line.fee_amount)));
const discount = computed(() => moneyCents(props.discountAmount));
const allocated = computed(() =>
  current.value.length === props.depositAllocations.length
    ? totalCents(props.depositAllocations.map(item => item.amount))
    : null
);
const result = computed(() => {
  if (!props.statement) return null;
  const { outstanding_amount: outstanding, available_deposit_amount: available } = props.statement;
  return previewGoods(outstanding, available, cash.value, allocated.value, props.discountAmount);
});
const maximum = computed(() => {
  const outstanding = moneyCents(props.statement?.outstanding_amount || '');
  if (outstanding === null || discount.value === null || cash.value === null) return '0.00';
  const value = outstanding - cash.value - discount.value;
  return moneyText(value > 0n ? value : 0n);
});
const bankAfter = computed(() => {
  const bank = moneyCents(props.statement?.bank_received_amount || '');
  return bank === null || cash.value === null ? null : bank + cash.value;
});
const needsReconfirm = computed(
  () => props.depositAllocations.length > 0 && selectionEtag.value !== props.statement?.etag
);

const allocationAmount = (id: string) => props.depositAllocations.find(item => item.deposit_id === id)?.amount || '';

function allocationError(row: ReceiptDepositOption) {
  if (!row.can_select || row.status !== 'ACTIVE') return row.blocked_reason || '该订金不可用，请重新选择。';
  const amount = moneyCents(allocationAmount(row.id));
  const available = moneyCents(row.available_amount);
  if (amount === null || amount <= 0n) return '请输入大于零的金额，最多两位小数。';
  return available === null || amount > available ? `不能超过该笔可用余额 ${row.available_amount} 元。` : '';
}

const amountsValid = computed(
  () => Boolean(result.value) && !result.value?.error && !current.value.some(row => allocationError(row))
);
const cashValid = computed(() => {
  if (fees.value === null) return false;
  if (props.pureDeposit && (props.accountLines.length > 0 || props.uploadIds.length > 0)) return false;
  return cash.value === 0n || props.uploadIds.length > 0;
});
const valid = computed(() => amountsValid.value && cashValid.value && !stale.value && !needsReconfirm.value);

watch(valid, value => emit('validity', value), { immediate: true });
watch(
  result,
  value =>
    emit('summary', {
      settledAmount: moneyText(value?.settled ?? null),
      outstandingAfter: moneyText(value?.after ?? null)
    }),
  { immediate: true }
);
watch(
  () => props.statement?.id,
  () => {
    selected.value = [];
    stale.value = false;
    touched.value = false;
    picker.value = false;
  }
);
watch(
  () => props.statement?.etag,
  () => {
    stale.value = false;
  }
);

const summaryRows = computed<AmountRow[]>(() => {
  const { statement } = props;
  const after = result.value?.after ?? null;
  return [
    { label: '对账金额', value: statement?.amount },
    { label: '当前有效折让', value: statement?.discount_amount },
    { label: '当前已核销', value: statement?.settled_amount },
    { label: '当前未付', value: statement?.outstanding_amount },
    { label: '本次实际到账', value: moneyText(cash.value), divider: true },
    { label: '本次订金抵扣', value: moneyText(allocated.value) },
    { label: '本次折让', value: moneyText(discount.value) },
    { label: '本次核销', value: moneyText(result.value?.settled ?? null) },
    { label: '核销后未付', value: moneyText(after), strong: true, danger: after !== null && after < 0n },
    { label: '可用订金（核销后）', value: moneyText(result.value?.availableAfter ?? null), divider: true },
    { label: '累计银行到账（本次后）', value: moneyText(bankAfter.value) },
    { label: '本次手续费（不抵债）', value: moneyText(fees.value) }
  ];
});

function updateAllocations(value: ReceiptDepositAllocationInput[]) {
  emit('update:depositAllocations', value);
  touched.value = true;
}

/** 重复选入时保留已填的核销金额，新选入的默认抵扣全部余额 */
function confirm(rows: ReceiptDepositOption[]) {
  selected.value = rows;
  selectionEtag.value = props.statement?.etag || '';
  updateAllocations(
    rows.map(row => ({
      deposit_id: row.id,
      amount: props.depositAllocations.find(item => item.deposit_id === row.id)?.amount ?? row.available_amount
    }))
  );
}

const remove = (id: string) => updateAllocations(props.depositAllocations.filter(item => item.deposit_id !== id));
const allocationChanged = (id: string, amount: string) =>
  updateAllocations(props.depositAllocations.map(item => (item.deposit_id === id ? { ...item, amount } : item)));

function discountChanged(value: string) {
  emit('update:discountAmount', value);
  touched.value = true;
}
</script>

<template>
  <div class="goods-workspace">
    <div class="min-w-0 flex-col gap-20px">
      <ElCheckbox
        class="pure-option h-24px!"
        :model-value="pureDeposit"
        :disabled="disabled || !statement"
        @change="emit('update:pureDeposit', Boolean($event))"
      >
        仅订金核销，无新到账
      </ElCheckbox>
      <slot name="accounts" />
      <section class="flex-col gap-8px">
        <header class="flex-y-center gap-12px">
          <h3 class="text-14px font-600">订金抵扣</h3>
          <span class="text-secondary">
            仅本对账单 · 当前可用 {{ statement?.available_deposit_amount || '—' }} 元，未用余额可留待下次核销。
          </span>
          <ElButton
            class="ml-auto"
            type="primary"
            plain
            :disabled="disabled || !statement || stale"
            @click="picker = true"
          >
            选择订金
          </ElButton>
        </header>
        <p v-if="!current.length" class="border-1 border-line rounded-6px border-dashed p-12px text-secondary">
          {{ pureDeposit ? '请选择本对账单的订金并填写核销金额。' : '未选择订金，本次仅按实际到账核销。' }}
        </p>
        <div
          v-for="row in current"
          :key="row.id"
          class="flex flex-wrap items-center gap-x-16px border-1 border-line rounded-6px border-solid px-12px pt-10px"
        >
          <div class="min-w-200px flex-1 pb-10px leading-20px">
            <strong class="font-600">{{ row.number }}</strong>
            <span class="block text-12px text-secondary">
              {{ row.received_on || '到账日期缺失' }} · 原收款 {{ row.deposit_amount }} 元 · 未用
              {{ row.available_amount }} 元
            </span>
          </div>
          <ElFormItem class="w-180px" label="本次核销（元）" :error="allocationError(row)">
            <ElInput
              :model-value="allocationAmount(row.id)"
              :aria-label="`${row.number}本次核销金额`"
              inputmode="decimal"
              maxlength="23"
              :disabled="disabled"
              @update:model-value="allocationChanged(row.id, $event)"
            />
          </ElFormItem>
          <div class="flex gap-8px">
            <ElButton
              v-for="file in row.attachments"
              :key="file.file_id"
              link
              type="primary"
              @click="emit('preview', row.id, file)"
            >
              原水单
            </ElButton>
            <ElButton link type="danger" :disabled="disabled" @click="remove(row.id)">移除</ElButton>
          </div>
        </div>
      </section>
      <slot name="uploads" />
    </div>
    <aside class="summary-panel" aria-label="本次核销结果">
      <h3 class="text-14px font-600">本次核销结果</h3>
      <p class="text-12px text-secondary">到账与订金抵扣计入核销；折让单列。</p>
      <ElFormItem
        class="my-8px"
        label="本次折让（元）"
        :error="touched && discount === null ? '请输入最多两位小数的非负金额' : ''"
      >
        <ElInput
          :model-value="discountAmount"
          aria-label="本次折让（元）"
          inputmode="decimal"
          maxlength="23"
          :disabled="disabled || !statement"
          @update:model-value="discountChanged"
        />
      </ElFormItem>
      <AmountList :rows="summaryRows" />
      <p class="mt-10px text-12px text-secondary">
        核销后未付不能为负；未用订金也不能超过剩余未付。最终金额以保存时核对的余额为准。
      </p>
      <ElAlert
        v-if="stale"
        class="mt-8px"
        title="账单资金已变化，当前输入已保留。请刷新并比较余额。"
        type="warning"
        :closable="false"
      >
        <ElButton size="small" :disabled="disabled" @click="emit('refresh')">刷新账单余额</ElButton>
      </ElAlert>
      <p v-else-if="needsReconfirm" class="mt-8px text-danger" role="alert">
        账单余额已刷新，请打开“选择订金”重新确认可用余额及核销金额。
      </p>
      <p v-if="touched && result?.error" class="mt-8px text-danger" role="alert">{{ result.error }}</p>
    </aside>
    <GoodsDepositDialog
      v-if="statement"
      v-model="picker"
      :statement="statement"
      :selected="current"
      :selection-etag="selectionEtag"
      :maximum-amount="maximum"
      @confirm="confirm"
      @preview="(id, file) => emit('preview', id, file)"
      @stale="stale = true"
    />
  </div>
</template>

<style scoped lang="scss">
@use './workspace' as *;

.goods-workspace {
  @include receipt-workspace;
}

.summary-panel {
  @include summary-panel;
}
</style>
