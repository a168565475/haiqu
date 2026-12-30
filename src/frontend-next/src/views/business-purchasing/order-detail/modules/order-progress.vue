<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { actOnPayment, fetchBizOrder, removeOrderRecord } from '@/api/businessPurchasing';
import { formatDate, formatQuantity } from '@/utils/format';
import type { OrderDetail, Payment, RecordKind, Versioned } from '@/types/businessPurchasing';
import StatusTag from '@/components/list/status-tag.vue';
import ApprovalLine from '../../shared/approval-line.vue';
import { bizError } from '../../shared/biz-access';
import FilePicker from '../../shared/file-picker.vue';
import { paymentTermOf, paymentTone, yuan } from '../../shared/payment-status';
import SlipCell from '../../shared/slip-cell.vue';
import SlipSheet from '../../shared/slip-sheet.vue';
import { isLive } from './flow';

/** 钱付了多少、货出了多少、票收到没，一次看一样 */
const props = defineProps<{ order: OrderDetail; only: 'pay' | 'ship' | 'invoice' }>();
const emit = defineEmits<{
  changed: [result: Versioned<OrderDetail>];
  open: [payment: Payment];
}>();
const busy = ref('');

const can = (action: OrderDetail['allowed_actions'][number]) => props.order.allowed_actions.includes(action);
const money = computed(() => props.order.money);
const owed = computed(() => {
  const owing = Number(money.value.owing);
  if (props.order.status === 'CANCELLED') return { label: '供应商退了', text: yuan(money.value.refunded), off: false };
  return { label: owing < 0 ? '多付' : '还欠', text: yuan(Math.abs(owing)), off: owing < 0 };
});
/** 扣款、加款、退款；样品费抵的也在里面 */
const adjusted = (row: OrderDetail['adjustments'][number]) => {
  if (row.kind !== 'ADJUST') return row.kind_label;
  return Number(row.amount) < 0 ? '扣款' : '加款';
};
const INVOICES = { UNTAXED: '不含税', RECEIVED: '收齐了', PART: '收到一部分', MISSING: '没收到' };
const difference = computed(() => props.order.row.difference ?? 0);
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
    <template v-if="only === 'pay'">
      <SlipSheet label="付款">
        <SlipCell label="应付">{{ yuan(money.payable) }}</SlipCell>
        <SlipCell label="已付">{{ yuan(money.paid) }}</SlipCell>
        <SlipCell :label="owed.label">
          <strong :class="{ 'is-off': owed.off }">{{ owed.text }}</strong>
        </SlipCell>
        <SlipCell label="付款方式">{{ paymentTermOf(order) }}</SlipCell>
      </SlipSheet>
      <table v-if="order.payments.length" class="ledger">
        <thead>
          <tr>
            <th>款项</th>
            <th class="is-number">金额</th>
            <th>付款公司</th>
            <th>审批</th>
            <th>付款日期</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in order.payments" :key="row.id" :class="{ 'is-dropped': !isLive(row) }">
            <td>{{ row.kind_label }}</td>
            <td class="is-number">{{ yuan(row.amount) }}</td>
            <td>{{ row.payer?.name || '—' }}</td>
            <td><ApprovalLine :steps="row.steps" /></td>
            <td>{{ formatDate(row.paid_on) }}</td>
            <td><StatusTag :label="row.status_label" :tone="paymentTone[row.status]" /></td>
            <td>
              <ElButton size="small" @click="emit('open', row)">
                {{ row.allowed_actions.includes('approve') ? '审批' : '查看' }}
              </ElButton>
              <ElButton
                v-if="row.allowed_actions.includes('withdraw')"
                size="small"
                :loading="busy === row.id"
                @click="withdraw(row)"
              >
                撤回
              </ElButton>
            </td>
          </tr>
        </tbody>
      </table>
      <table v-if="order.adjustments.length" class="ledger">
        <thead>
          <tr>
            <th>扣款、加款</th>
            <th class="is-number">金额</th>
            <th>日期</th>
            <th>原因</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in order.adjustments" :key="row.id">
            <td>{{ adjusted(row) }}</td>
            <td class="is-number">{{ yuan(row.amount) }}</td>
            <td>{{ formatDate(row.happened_on) }}</td>
            <td>{{ row.reason }}</td>
            <td>
              <ElButton
                v-if="!row.fixed && can(row.kind === 'REFUND' ? 'refund' : 'record')"
                size="small"
                :aria-label="`删掉这笔${row.kind_label}`"
                @click="
                  remove(row.kind === 'REFUND' ? 'refund' : 'adjustment', row.id, `${row.reason} ${yuan(row.amount)}`)
                "
              >
                删除
              </ElButton>
            </td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-if="only === 'ship'">
      <SlipSheet label="出货">
        <SlipCell label="订单数量">{{ formatQuantity(order.totals.quantity) }}</SlipCell>
        <SlipCell label="已出">{{ formatQuantity(order.row.shipped) }}</SlipCell>
        <SlipCell :label="difference > 0 ? '多出' : '还差'" wide>
          <strong :class="{ 'is-off': difference > 0 }">
            {{ formatQuantity(order.row.shipped ? Math.abs(difference) : order.totals.quantity) }}
          </strong>
        </SlipCell>
      </SlipSheet>
      <table v-if="order.batch_progress.length" class="ledger">
        <thead>
          <tr>
            <th>分批</th>
            <th>交期</th>
            <th class="is-number">数量</th>
            <th class="is-number">已出</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(batch, index) in order.batch_progress" :key="batch.id">
            <td>第 {{ index + 1 }} 批</td>
            <td>{{ formatDate(batch.delivery_on) }}</td>
            <td class="is-number">{{ formatQuantity(batch.quantity) }}</td>
            <td class="is-number">{{ formatQuantity(batch.shipped) }}</td>
          </tr>
        </tbody>
      </table>
      <table v-if="order.shipments.length" class="ledger">
        <thead>
          <tr>
            <th>出货日期</th>
            <th class="is-number">数量</th>
            <th v-if="order.batch_progress.length">分批</th>
            <th>备注</th>
            <th v-if="can('record')">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in order.shipments" :key="row.id">
            <td>{{ formatDate(row.shipped_on) }}</td>
            <td class="is-number">{{ formatQuantity(row.quantity) }}</td>
            <td v-if="order.batch_progress.length">{{ row.batch ? `第 ${row.batch} 批` : '—' }}</td>
            <td>{{ row.note || '—' }}</td>
            <td v-if="can('record')">
              <ElButton
                size="small"
                aria-label="删掉这次出货"
                @click="
                  remove('shipment', row.id, `${formatDate(row.shipped_on)} 出货 ${formatQuantity(row.quantity)}`)
                "
              >
                删除
              </ElButton>
            </td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-if="only === 'invoice'">
      <SlipSheet label="发票">
        <SlipCell label="状态" :wide="!order.taxed">{{ INVOICES[order.row.invoice] }}</SlipCell>
        <template v-if="order.taxed">
          <SlipCell label="应收票">{{ yuan(money.payable) }}</SlipCell>
          <SlipCell label="已收票">{{ yuan(money.invoiced) }}</SlipCell>
          <SlipCell label="还差">
            <strong>{{ yuan(Math.max(Number(money.payable) - Number(money.invoiced), 0)) }}</strong>
          </SlipCell>
        </template>
      </SlipSheet>
      <table v-if="order.invoices.length" class="ledger">
        <thead>
          <tr>
            <th>收到日期</th>
            <th class="is-number">金额</th>
            <th>发票</th>
            <th v-if="can('record')">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in order.invoices" :key="row.id">
            <td>{{ formatDate(row.received_on) }}</td>
            <td class="is-number">{{ yuan(row.amount) }}</td>
            <td><FilePicker v-if="row.files.length" :model-value="row.files" label="发票" readonly tiny /></td>
            <td v-if="can('record')">
              <ElButton
                size="small"
                aria-label="删掉这张发票"
                @click="remove('invoice', row.id, `${formatDate(row.received_on)} 发票 ${yuan(row.amount)}`)"
              >
                删除
              </ElButton>
            </td>
          </tr>
        </tbody>
      </table>
    </template>
  </section>
</template>

<style scoped lang="scss">
@use '../../shared/ledger';

.progress {
  display: grid;
  gap: 16px;
}

strong {
  font-size: 16px;
  font-weight: 600;
}

.is-off {
  color: var(--erp-color-danger);
}

.ledger .el-button + .el-button {
  margin-left: 8px;
}
</style>
