<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Close } from '@element-plus/icons-vue';
import { actOnPayment, applyOrderPayment, fetchBizOrder, removeOrderRecord } from '@/api/businessPurchasing';
import { formatDate, formatQuantity } from '@/utils/format';
import type { OrderDetail, Payment, PaymentKind, RecordKind, Versioned } from '@/types/businessPurchasing';
import StatusTag from '@/components/list/status-tag.vue';
import ApplyDialog from '../../shared/apply-dialog.vue';
import { bizError } from '../../shared/biz-access';
import FilePicker from '../../shared/file-picker.vue';
import { paymentTone, yuan } from '../../shared/payment-status';
import RecordDialog from './record-dialog.vue';

/** 一张订单走到哪了：钱付了多少、货出了多少、票和正本收到没 */
const props = defineProps<{ order: OrderDetail }>();
const emit = defineEmits<{ changed: [result: Versioned<OrderDetail>]; original: [] }>();
const applyDialog = useTemplateRef<InstanceType<typeof ApplyDialog>>('applyDialog');
const recordDialog = useTemplateRef<InstanceType<typeof RecordDialog>>('recordDialog');
const busy = ref('');

const can = (action: OrderDetail['allowed_actions'][number]) => props.order.allowed_actions.includes(action);
const money = computed(() => props.order.money);
const owing = computed(() => Number(money.value.owing));
const deposited = computed(() => props.order.payments.some(row => row.kind === 'DEPOSIT' && isLive(row)));
const difference = computed(() => props.order.row.difference ?? 0);
const canApply = computed(() => can('apply') && Number(money.value.available) > 0);

function isLive(payment: Payment) {
  return !['REJECTED', 'WITHDRAWN'].includes(payment.status);
}
const paymentNote = (row: Payment) =>
  [
    row.paid_on && `${formatDate(row.paid_on)} 付`,
    row.status === 'REJECTED' && `${row.decided_by || '钉钉'}：${row.reason}`,
    row.status === 'WITHDRAWN' && row.reason,
    row.approval_error && `没发到钉钉：${row.approval_error}`,
    row.note
  ]
    .filter(Boolean)
    .join('，');

function apply(kind: Exclude<PaymentKind, 'SAMPLE'>) {
  const { available } = money.value;
  const wanted =
    kind === 'DEPOSIT' ? Math.min(Number(props.order.deposit_amount), Number(available)) : Number(available);
  applyDialog.value?.open({
    title: kind === 'DEPOSIT' ? '申请定金' : '申请尾款',
    amount: wanted.toFixed(2),
    limit: available,
    hasAccount: props.order.has_account,
    done: '已提交，等审批。',
    submit: async (body, key) => emit('changed', await applyOrderPayment(props.order.id, { ...body, kind }, key))
  });
}

async function run(name: string, action: () => Promise<Versioned<OrderDetail>>) {
  if (busy.value) return;
  busy.value = name;
  try {
    emit('changed', await action());
  } catch (error) {
    ElMessage.error(bizError(error, '操作失败，请重试。'));
  } finally {
    busy.value = '';
  }
}
const withdraw = (payment: Payment) =>
  run(payment.id, async () => {
    await actOnPayment(payment, 'withdraw');
    return fetchBizOrder(props.order.id);
  });
async function remove(kind: RecordKind, id: string, text: string) {
  const agreed = await ElMessageBox.confirm(text, '登记错了，删掉？', {
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false);
  if (agreed) await run(id, () => removeOrderRecord(props.order.id, kind, id));
}
</script>

<template>
  <section class="progress" aria-label="付款、出货、发票">
    <section aria-label="付款">
      <header>
        <h2>付款</h2>
        <strong v-if="order.status === 'CANCELLED'">已付 {{ yuan(money.paid) }}</strong>
        <strong v-else-if="owing > 0">还欠 {{ yuan(owing) }}</strong>
        <strong v-else-if="owing < 0" class="is-off">多付 {{ yuan(-owing) }}</strong>
        <strong v-else class="is-done">付清了</strong>
      </header>
      <p class="minor">
        <template v-if="order.status === 'CANCELLED'">供应商退了 {{ yuan(money.refunded) }}</template>
        <template v-else>应付 {{ yuan(money.payable) }}，已付 {{ yuan(money.paid) }}</template>
      </p>
      <ul>
        <li v-for="row in order.payments" :key="row.id" :class="{ 'is-dropped': !isLive(row) }">
          <span>{{ row.kind_label }}</span>
          <span class="is-number">{{ yuan(row.amount) }}</span>
          <StatusTag :label="row.status_label" :tone="paymentTone[row.status]" />
          <ElButton
            v-if="row.allowed_actions.includes('withdraw')"
            link
            type="primary"
            :loading="busy === row.id"
            @click="withdraw(row)"
          >
            撤回
          </ElButton>
          <p v-if="paymentNote(row)" class="minor">{{ paymentNote(row) }}</p>
          <FilePicker v-if="row.receipts.length" :model-value="row.receipts" label="回单" readonly />
        </li>
        <li v-for="row in order.adjustments" :key="row.id">
          <span>{{ row.kind === 'ADJUST' ? (Number(row.amount) < 0 ? '扣款' : '加款') : row.kind_label }}</span>
          <span class="is-number">{{ yuan(row.amount) }}</span>
          <span class="minor">{{ formatDate(row.happened_on) }}</span>
          <button
            v-if="!row.fixed && can(row.kind === 'REFUND' ? 'refund' : 'record')"
            type="button"
            class="remove"
            :aria-label="`删掉这笔${row.kind_label}`"
            @click="
              remove(row.kind === 'REFUND' ? 'refund' : 'adjustment', row.id, `${row.reason} ${yuan(row.amount)}`)
            "
          >
            <ElIcon :size="12"><Close /></ElIcon>
          </button>
          <p class="minor">{{ row.reason }}</p>
        </li>
      </ul>
      <footer>
        <ElButton
          v-if="canApply && !deposited && Number(order.deposit_amount)"
          type="primary"
          @click="apply('DEPOSIT')"
        >
          申请定金
        </ElButton>
        <ElButton v-if="canApply" @click="apply('BALANCE')">申请尾款</ElButton>
        <ElButton v-if="can('record')" @click="recordDialog?.open('adjustment')">扣款、加款</ElButton>
        <ElButton v-if="can('refund') && Number(money.paid)" @click="recordDialog?.open('refund')">供应商退款</ElButton>
      </footer>
    </section>

    <section aria-label="出货">
      <header>
        <h2>出货</h2>
        <strong v-if="!order.row.shipped" class="is-none">还没出</strong>
        <strong v-else-if="difference < 0">还差 {{ formatQuantity(-difference) }}</strong>
        <strong v-else-if="difference > 0" class="is-off">多 {{ formatQuantity(difference) }}</strong>
        <strong v-else class="is-done">出齐了</strong>
      </header>
      <p class="minor">
        数量 {{ formatQuantity(order.totals.quantity) }}，出了 {{ formatQuantity(order.row.shipped) }}
      </p>
      <p v-for="(batch, index) in order.batch_progress" :key="batch.id" class="minor">
        第 {{ index + 1 }} 批 {{ formatDate(batch.delivery_on) }}，出了 {{ formatQuantity(batch.shipped) }}/{{
          formatQuantity(batch.quantity)
        }}
      </p>
      <ul>
        <li v-for="row in order.shipments" :key="row.id">
          <span>{{ formatDate(row.shipped_on) }}</span>
          <span class="is-number">{{ formatQuantity(row.quantity) }}</span>
          <span class="minor">{{ row.batch ? `第 ${row.batch} 批` : '' }}</span>
          <button
            v-if="can('record')"
            type="button"
            class="remove"
            aria-label="删掉这次出货"
            @click="remove('shipment', row.id, `${formatDate(row.shipped_on)} 出货 ${formatQuantity(row.quantity)}`)"
          >
            <ElIcon :size="12"><Close /></ElIcon>
          </button>
          <p v-if="row.note" class="minor">{{ row.note }}</p>
        </li>
      </ul>
      <footer>
        <ElButton v-if="can('record')" @click="recordDialog?.open('shipment')">登记出货</ElButton>
      </footer>
    </section>

    <section aria-label="发票">
      <header>
        <h2>发票</h2>
        <strong v-if="order.row.invoice === 'UNTAXED'" class="is-none">不含税</strong>
        <strong v-else-if="order.row.invoice === 'RECEIVED'" class="is-done">收齐了</strong>
        <strong v-else-if="order.row.invoice === 'PART'">
          差 {{ yuan(Number(money.payable) - Number(money.invoiced)) }}
        </strong>
        <strong v-else class="is-none">没收到</strong>
      </header>
      <ul>
        <li v-for="row in order.invoices" :key="row.id">
          <span>{{ formatDate(row.received_on) }}</span>
          <span class="is-number">{{ yuan(row.amount) }}</span>
          <span></span>
          <button
            v-if="can('record')"
            type="button"
            class="remove"
            aria-label="删掉这张发票"
            @click="remove('invoice', row.id, `${formatDate(row.received_on)} 发票 ${yuan(row.amount)}`)"
          >
            <ElIcon :size="12"><Close /></ElIcon>
          </button>
          <FilePicker v-if="row.files.length" :model-value="row.files" label="发票" readonly />
        </li>
      </ul>
      <footer v-if="order.taxed">
        <ElButton v-if="can('record')" @click="recordDialog?.open('invoice')">登记发票</ElButton>
      </footer>
    </section>

    <section aria-label="正本合同">
      <header>
        <h2>正本合同</h2>
        <strong v-if="order.original.received_on" class="is-done">收到了</strong>
        <strong v-else class="is-none">没收到</strong>
      </header>
      <p v-if="order.original.received_on" class="minor">
        {{ formatDate(order.original.received_on) }}
        <template v-if="order.original.version_number">第 {{ order.original.version_number }} 版</template>
      </p>
      <FilePicker
        v-if="order.original.files.length"
        class="px-16px py-6px"
        :model-value="order.original.files"
        label="扫描件"
        readonly
      />
      <footer>
        <ElButton v-if="can('original')" @click="emit('original')">
          {{ order.original.received_on ? '修改' : '登记收到' }}
        </ElButton>
      </footer>
    </section>
    <ApplyDialog ref="applyDialog" />
    <RecordDialog ref="recordDialog" :order="order" @saved="emit('changed', $event)" />
  </section>
</template>

<style scoped lang="scss">
.progress {
  display: grid;
  flex: none;
  grid-template-columns: minmax(0, 1.5fr) repeat(3, minmax(0, 1fr));
  overflow: hidden;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);

  > section {
    display: flex;
    min-width: 0;
    flex-direction: column;
    padding-bottom: 14px;

    + section {
      border-left: 1px solid var(--erp-color-border);
    }
  }
}

header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 16px 4px;

  h2 {
    font-size: 15px;
    font-weight: 600;
    line-height: 24px;
  }

  strong {
    font-size: 16px;
    font-weight: 600;
  }
}

.is-done {
  color: var(--erp-color-success);
}

.is-off {
  color: var(--erp-color-danger);
}

.is-none {
  color: var(--erp-color-text-secondary);
  font-weight: 400;
}

.minor {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 20px;
}

section > .minor {
  padding: 0 16px 4px;
}

li {
  display: grid;
  align-items: center;
  gap: 2px 12px;
  grid-template-columns: 84px minmax(0, 1fr) 76px 32px;
  padding: 5px 16px;
  line-height: 22px;

  p,
  .picker {
    grid-column: 1 / -1;
  }

  &.is-dropped {
    color: var(--erp-color-text-secondary);
  }
}

.is-number {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.remove {
  width: 24px;
  height: 24px;
  color: var(--erp-color-text-secondary);
  background: transparent;
  cursor: pointer;
  opacity: 0;
}

li:hover .remove,
.remove:focus-visible {
  opacity: 1;
}

footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding: 10px 16px 0;

  .el-button {
    margin-left: 0;
  }
}

@media (max-width: 1300px) {
  .progress {
    grid-template-columns: repeat(2, minmax(0, 1fr));

    > section:nth-child(3) {
      border-left: 0;
    }

    > section:nth-child(n + 3) {
      border-top: 1px solid var(--erp-color-border);
    }
  }
}
</style>
