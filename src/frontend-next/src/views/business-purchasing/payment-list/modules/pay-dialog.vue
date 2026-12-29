<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { actOnPayment } from '@/api/businessPurchasing';
import type { BizFile, Payment } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isStale } from '../../shared/biz-access';
import FilePicker from '../../shared/file-picker.vue';
import { today, yuan } from '../../shared/payment-status';

/** 财务在银行付完，回来登记哪天付的。账号能一键复制 */
const emit = defineEmits<{ saved: [] }>();
const payment = ref<Payment>();
const visible = ref(false);
const saving = ref(false);
const error = ref('');
const paidOn = ref('');
const receipts = ref<BizFile[]>([]);
const lines = computed(() => {
  const row = payment.value;
  if (!row) return [];
  return [
    { label: '金额', text: yuan(row.amount), copy: Number(row.amount).toFixed(2) },
    { label: '户名', text: row.payee.holder || row.supplier_name, copy: row.payee.holder || row.supplier_name },
    { label: '开户行', text: row.payee.bank || '—', copy: row.payee.bank },
    { label: '账号', text: row.payee.number, copy: row.payee.number }
  ];
});

function open(row: Payment) {
  payment.value = row;
  paidOn.value = today();
  receipts.value = [];
  error.value = '';
  visible.value = true;
}
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success('已复制。');
  } catch {
    ElMessage.warning('复制不了，请手动选中复制。');
  }
}
async function submit() {
  if (!payment.value || saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    await actOnPayment(payment.value, 'pay', {
      paid_on: paidOn.value,
      file_ids: receipts.value.map(file => file.id)
    });
    visible.value = false;
    ElMessage.success('付款已登记。');
    emit('saved');
  } catch (cause) {
    error.value = isStale(cause) ? '别人刚处理过这笔，请关掉刷新再看。' : bizError(cause, '登记失败，请重试。');
  } finally {
    saving.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" :title="`登记付款 ${payment?.source_no ?? ''}`" :width="480">
    <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
    <dl class="payee">
      <template v-for="line in lines" :key="line.label">
        <dt>{{ line.label }}</dt>
        <dd>{{ line.text }}</dd>
        <ElButton v-if="line.copy" size="small" :aria-label="`复制${line.label}`" @click="copy(line.copy)">
          复制
        </ElButton>
        <span v-else></span>
      </template>
    </dl>
    <ElForm label-position="top" @submit.prevent="submit">
      <ElFormItem label="付款日期" required>
        <ElDatePicker v-model="paidOn" value-format="YYYY-MM-DD" :clearable="false" />
      </ElFormItem>
      <ElFormItem label="回单">
        <FilePicker v-model="receipts" label="回单" kind="document" :pasting="visible" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">已经付了</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.payee {
  display: grid;
  align-items: center;
  gap: 8px 12px;
  grid-template-columns: 56px minmax(0, 1fr) auto;
  margin-bottom: 16px;
  line-height: 24px;

  dt {
    color: var(--erp-color-text-secondary);
  }

  dd {
    overflow-wrap: anywhere;
    font-weight: 500;
  }
}
</style>
