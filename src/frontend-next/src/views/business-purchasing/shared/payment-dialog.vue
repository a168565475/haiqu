<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue';
import { ElMessage } from 'element-plus';
import { actOnPayment, fetchBizOptions, fetchBizOrder } from '@/api/businessPurchasing';
import { formatDate } from '@/utils/format';
import type { BizFile, BuyerCompany, OrderDetail, Payment } from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { bizError, isStale } from './biz-access';
import FilePicker from './file-picker.vue';
import FileViewer from './file-viewer.vue';
import { paymentTermOf, signatures, today, wideWindow, yuan } from './payment-status';
import SignRow from './sign-row.vue';
import SlipCell from './slip-cell.vue';
import SlipSheet from './slip-sheet.vue';

/** 付款单。批、付、查都是这一张：轮到批的定哪家付，轮到付的填日期和回单，别人只看 */
const emit = defineEmits<{ saved: [] }>();
const payment = ref<Payment>();
const order = ref<OrderDetail>();
const reading = ref(false);
const buyers = ref<BuyerCompany[]>([]);
const visible = ref(false);
const working = ref(false);
const rejecting = ref(false);
const reason = ref('');
const payer = ref('');
const paidOn = ref('');
const receipts = ref<BizFile[]>([]);
const error = ref('');
const reasonField = useTemplateRef<{ focus: () => void }>('reasonField');

const can = (action: Payment['allowed_actions'][number]) => payment.value?.allowed_actions.includes(action) ?? false;
const deciding = computed(() => can('approve'));
const paying = computed(() => can('pay'));
/** 付款的人不用再看合同；样品费没有合同 */
const withContract = computed(() => Boolean(payment.value?.order_id) && !paying.value);
const title = computed(() => {
  let name = '付款单';
  if (deciding.value) name = '审批付款';
  if (paying.value) name = '登记付款';
  return payment.value ? `${name} ${payment.value.source_no}` : name;
});
const contract = computed(() => order.value?.review.files ?? []);
const noContract = computed(() => {
  if (reading.value) return '正在打开合同…';
  return order.value ? '没有存盖章合同' : '合同打不开';
});
/** 这笔付完还欠多少；已经付了的，钱已经算在里面 */
const left = computed(() => {
  const money = order.value?.money;
  if (!money || !payment.value) return '';
  return yuan(Number(money.owing) - (payment.value.status === 'PAID' ? 0 : Number(payment.value.amount)));
});
const usable = computed(() => buyers.value.filter(row => !row.is_disabled || row.id === payer.value));
const account = computed(() => {
  const row = payment.value;
  if (!row) return [];
  const holder = row.payee.holder || row.supplier_name;
  return [
    { label: '收款户名', text: holder, wide: true },
    { label: '开户行', text: row.payee.bank, wide: true },
    { label: '账号', text: row.payee.number, wide: true }
  ];
});

async function open(row: Payment) {
  payment.value = row;
  order.value = undefined;
  payer.value = row.payer?.id ?? '';
  paidOn.value = today();
  receipts.value = [];
  rejecting.value = false;
  reason.value = '';
  error.value = '';
  reading.value = true;
  visible.value = true;
  // 看不到订单也能批，只是少了合同那几样
  const [options, found] = await Promise.all([
    deciding.value ? fetchBizOptions().catch(() => undefined) : undefined,
    withContract.value && row.order_id ? fetchBizOrder(row.order_id).catch(() => undefined) : undefined
  ]);
  if (payment.value?.id !== row.id) return;
  buyers.value = options?.buyers ?? [];
  order.value = found?.data;
  reading.value = false;
}
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success('已复制。');
  } catch {
    ElMessage.warning('复制不了，请手动选中复制。');
  }
}
async function send(
  action: 'approve' | 'reject' | 'pay',
  body: Record<string, unknown>,
  done: (saved: Payment) => string
) {
  if (!payment.value || working.value) return;
  working.value = true;
  error.value = '';
  try {
    const saved = await actOnPayment(payment.value, action, body);
    visible.value = false;
    ElMessage.success(done(saved));
    emit('saved');
  } catch (cause) {
    error.value = isStale(cause) ? '别人刚处理过这笔，请关掉刷新再看。' : bizError(cause, '操作失败，请重试。');
  } finally {
    working.value = false;
  }
}
function approve() {
  if (!payer.value) {
    error.value = '请选付款公司。';
    return;
  }
  send('approve', { payer: payer.value }, saved => {
    const next = saved.steps.find(step => step.state === 'now');
    return `已同意，${next ? `等 ${next.who.join('、')} 批` : '可以付款了'}。`;
  });
}
async function startReject() {
  rejecting.value = true;
  await nextTick();
  reasonField.value?.focus();
}
function reject() {
  if (!reason.value.trim()) error.value = '请填写退回的原因。';
  else send('reject', { reason: reason.value }, () => '已退回。');
}
const pay = () =>
  send('pay', { paid_on: paidOn.value, file_ids: receipts.value.map(file => file.id) }, () => '付款已登记。');
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="withContract ? wideWindow() : 640">
    <ElAlert v-if="error" class="mb-12px" type="error" :title="error" :closable="false" show-icon />
    <div v-if="payment" class="payment" :class="{ 'has-contract': withContract }">
      <FileViewer
        v-if="withContract"
        :key="payment.id"
        :model-value="contract"
        label="盖章合同"
        :empty="noContract"
        readonly
      />
      <SlipSheet label="付款单">
        <SlipCell label="款项">{{ payment.kind_label }}</SlipCell>
        <SlipCell label="单号">{{ payment.source_no }}</SlipCell>
        <SlipCell label="金额" wide>
          <strong class="amount">{{ yuan(payment.amount) }}</strong>
          <ElButton v-if="paying" size="small" aria-label="复制金额" @click="copy(Number(payment.amount).toFixed(2))">
            复制
          </ElButton>
        </SlipCell>
        <SlipCell label="付款公司" wide :required="deciding">
          <ElRadioGroup v-if="deciding && !rejecting && usable.length" v-model="payer" aria-label="付款公司">
            <ElRadio v-for="row in usable" :key="row.id" :value="row.id">
              {{ row.short_name || row.full_name }}
            </ElRadio>
          </ElRadioGroup>
          <template v-else>{{ payment.payer?.name || '—' }}</template>
        </SlipCell>
        <SlipCell v-for="row in account" :key="row.label" :label="row.label" :wide="row.wide">
          {{ row.text || '—' }}
          <ElButton v-if="paying && row.text" size="small" :aria-label="`复制${row.label}`" @click="copy(row.text)">
            复制
          </ElButton>
        </SlipCell>
        <template v-if="order">
          <SlipCell label="合同应付">{{ yuan(order.money.payable) }}</SlipCell>
          <SlipCell label="已付">{{ yuan(order.money.paid) }}</SlipCell>
          <SlipCell label="付完还欠" wide>{{ left }}</SlipCell>
          <SlipCell label="付款方式" wide>{{ paymentTermOf(order) }}</SlipCell>
        </template>
        <SlipCell label="品名" wide>{{ payment.product_name || '—' }}</SlipCell>
        <SlipCell v-if="payment.note" label="说明" wide>{{ payment.note }}</SlipCell>
        <SlipCell v-if="payment.warnings.length && !payment.paid_on" label="注意" wide>
          <span class="is-warning">{{ payment.warnings.join('；') }}</span>
        </SlipCell>
        <template v-if="paying">
          <SlipCell label="付款日期" required fill wide>
            <ElDatePicker v-model="paidOn" value-format="YYYY-MM-DD" :clearable="false" aria-label="付款日期" />
          </SlipCell>
          <SlipCell label="回单" wide>
            <FilePicker v-model="receipts" label="回单" kind="document" :pasting="visible" />
          </SlipCell>
        </template>
        <template v-else-if="payment.paid_on">
          <SlipCell label="付款日期" wide>{{ formatDate(payment.paid_on) }}</SlipCell>
          <SlipCell v-if="payment.receipts.length" label="回单" wide>
            <FilePicker :model-value="payment.receipts" label="回单" readonly />
          </SlipCell>
        </template>
        <SlipCell v-if="rejecting" label="退回原因" required fill wide>
          <ElInput
            ref="reasonField"
            v-model="reason"
            type="textarea"
            :autosize="{ minRows: 2 }"
            maxlength="500"
            aria-label="退回原因"
          />
        </SlipCell>
        <SlipCell v-else-if="payment.reason" :label="payment.status === 'REJECTED' ? '退回原因' : '撤回原因'" wide>
          <span class="is-danger">{{ payment.reason }}</span>
        </SlipCell>
        <SignRow :rows="signatures(payment)" />
      </SlipSheet>
    </div>
    <template #footer>
      <template v-if="rejecting">
        <ElButton @click="rejecting = false">不退了</ElButton>
        <ElButton type="danger" :loading="working" @click="reject">确认退回</ElButton>
      </template>
      <template v-else-if="deciding">
        <ElButton type="danger" plain @click="startReject">退回</ElButton>
        <ElButton type="primary" :loading="working" @click="approve">同意</ElButton>
      </template>
      <template v-else-if="paying">
        <ElButton @click="visible = false">取消</ElButton>
        <ElButton type="primary" :loading="working" @click="pay">已经付了</ElButton>
      </template>
      <ElButton v-else @click="visible = false">关闭</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.payment {
  display: grid;
  gap: 16px;
}

@media (width >= 960px) {
  .has-contract {
    grid-template-columns: minmax(0, 1fr) 420px;
  }
}

.amount {
  font-size: 24px;
  font-weight: 600;
  line-height: 32px;
}

.el-radio-group {
  gap: 0 20px;
}

.el-radio {
  height: 24px;
  margin-right: 0;
}

.el-button--small {
  margin-left: auto;
}

.is-warning {
  color: var(--erp-color-warning);
}

.is-danger {
  color: var(--erp-color-danger);
}
</style>
