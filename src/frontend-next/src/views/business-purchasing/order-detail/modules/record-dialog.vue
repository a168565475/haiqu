<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { addOrderRecord, newSubmitKey } from '@/api/businessPurchasing';
import { formatDate, formatQuantity } from '@/utils/format';
import type { BizFile, OrderDetail, RecordKind, Versioned } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isConflict } from '../../shared/biz-access';
import FilePicker from '../../shared/file-picker.vue';
import { today } from '../../shared/payment-status';

/** 登记出货、发票、扣款加款、供应商退款 */
const props = defineProps<{ order: OrderDetail }>();
const emit = defineEmits<{ saved: [result: Versioned<OrderDetail>] }>();
const TITLES: Record<RecordKind, string> = {
  shipment: '登记出货',
  invoice: '登记发票',
  adjustment: '扣款、加款',
  refund: '供应商退款'
};
const visible = ref(false);
const saving = ref(false);
const error = ref('');
const kind = ref<RecordKind>('shipment');
const form = reactive({ day: '', amount: '', reason: '', batch: '', sign: -1 });
const files = ref<BizFile[]>([]);
let key = '';

const batches = computed(() => props.order.batch_progress);
/** 默认填还没出的数量、还没收的票，少打几个字 */
function suggest(next: RecordKind, batch = '') {
  const { money, row, totals } = props.order;
  if (next === 'invoice') return String(Math.max(Number(money.payable) - Number(money.invoiced), 0) || '');
  if (next !== 'shipment') return '';
  const chosen = batches.value.find(item => item.id === batch);
  const left = chosen ? chosen.quantity - chosen.shipped : totals.quantity - row.shipped;
  return left > 0 ? String(left) : '';
}
function open(next: RecordKind) {
  kind.value = next;
  const batch = batches.value.find(item => item.shipped < item.quantity)?.id ?? batches.value[0]?.id ?? '';
  Object.assign(form, { day: today(), amount: suggest(next, batch), reason: '', batch, sign: -1 });
  files.value = [];
  error.value = '';
  key = newSubmitKey();
  visible.value = true;
}

function body(): Record<string, unknown> | null {
  const amount = Number(form.amount.replace(/[,，\s¥￥]/g, ''));
  if (!(amount > 0)) return null;
  const { day, reason } = form;
  if (kind.value === 'shipment') return { shipped_on: day, quantity: amount, batch: form.batch || null, note: reason };
  if (kind.value === 'invoice') return { received_on: day, amount, file_ids: files.value.map(file => file.id) };
  return { happened_on: day, amount: kind.value === 'adjustment' ? amount * form.sign : amount, reason };
}

async function submit() {
  if (saving.value) return;
  const sent = body();
  error.value = '';
  if (!sent) error.value = kind.value === 'shipment' ? '请填写出货数量。' : '请填写金额。';
  else if (['adjustment', 'refund'].includes(kind.value) && !form.reason.trim()) error.value = '请填写原因。';
  if (error.value || !sent) return;
  saving.value = true;
  try {
    emit('saved', await addOrderRecord(props.order.id, kind.value, { body: sent, key }));
    visible.value = false;
  } catch (cause) {
    if (isConflict(cause)) key = newSubmitKey();
    error.value = bizError(cause, '保存失败，请重试。');
  } finally {
    saving.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" :title="TITLES[kind]" :width="460">
    <ElForm label-position="top" @submit.prevent="submit">
      <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
      <ElFormItem v-if="kind === 'shipment' && batches.length" label="第几批" required>
        <ElSelect v-model="form.batch" aria-label="第几批" @change="form.amount = suggest('shipment', form.batch)">
          <ElOption
            v-for="(batch, index) in batches"
            :key="batch.id"
            :value="batch.id"
            :label="`第 ${index + 1} 批，${formatDate(batch.delivery_on)}，出了 ${formatQuantity(batch.shipped)}/${formatQuantity(batch.quantity)}`"
          />
        </ElSelect>
      </ElFormItem>
      <ElRadioGroup v-if="kind === 'adjustment'" v-model="form.sign" class="mb-12px">
        <ElRadioButton :value="-1">扣款（少付）</ElRadioButton>
        <ElRadioButton :value="1">加款（多付）</ElRadioButton>
      </ElRadioGroup>
      <div class="grid grid-cols-2 gap-x-16px">
        <ElFormItem :label="kind === 'shipment' ? '出货数量' : '金额'" required>
          <ElInput v-model="form.amount" inputmode="decimal" :aria-label="kind === 'shipment' ? '出货数量' : '金额'" />
        </ElFormItem>
        <ElFormItem :label="kind === 'invoice' ? '收到日期' : kind === 'shipment' ? '出货日期' : '日期'" required>
          <ElDatePicker v-model="form.day" class="w-full!" value-format="YYYY-MM-DD" :clearable="false" />
        </ElFormItem>
      </div>
      <ElFormItem v-if="kind === 'invoice'" label="发票照片或 PDF">
        <FilePicker v-model="files" label="发票" kind="document" :pasting="visible" />
      </ElFormItem>
      <ElFormItem v-else :label="kind === 'shipment' ? '备注' : '原因'" :required="kind !== 'shipment'">
        <ElInput v-model="form.reason" type="textarea" autosize maxlength="500" aria-label="原因或备注" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
