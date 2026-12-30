<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue';
import { applyOrderPayment, fetchBizOrder } from '@/api/businessPurchasing';
import { formatDate, formatDateTime } from '@/utils/format';
import type {
  OrderAction,
  OrderDetail,
  PaymentKind,
  RecordKind,
  Versioned,
  WorkbenchStep,
  WorkbenchStepKey
} from '@/types/businessPurchasing';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ApplyDialog from '../../shared/apply-dialog.vue';
import PaymentDialog from '../../shared/payment-dialog.vue';
import { paymentTermOf, yuan } from '../../shared/payment-status';
import StepMark from '../../shared/step-mark.vue';
import { canApply, canApplyDeposit } from './flow';
import ContractCheck from './contract-check.vue';
import FlowSlip from './flow-slip.vue';
import OrderProgress from './order-progress.vue';
import RecordDialog from './record-dialog.vue';
import type { MenuItem } from './use-order-menu';

/** 一张订单的流程：七步一条线，点哪一步看哪一步；能办的事交给操作栏的下拉 */
const props = withDefaults(
  defineProps<{
    order: OrderDetail;
    etag: string;
    busy: string;
    /** 列表上只要能办的事，不画这条线 */
    line?: boolean;
  }>(),
  { line: true }
);
const emit = defineEmits<{
  changed: [result: Versioned<OrderDetail>];
  stale: [];
  supplier: [];
  generate: [];
  download: [version: number, kind: 'pdf' | 'xlsx'];
}>();

const STEPS: { key: WorkbenchStepKey; label: string }[] = [
  { key: 'supplier', label: '选供应商' },
  { key: 'contract', label: '出合同' },
  { key: 'signed', label: '盖章' },
  { key: 'review', label: '审核' },
  { key: 'pay', label: '付款' },
  { key: 'ship', label: '出货' },
  { key: 'invoice', label: '收票' }
];
const PAPER = ['supplier', 'contract', 'signed', 'review'] as const;
const can = (action: OrderAction) => props.order.allowed_actions.includes(action);
const old = computed(() => Boolean(props.order.imported_from));
/** 旧合同前面几步没有记录；草稿还谈不上付款出货 */
const viewable = (key: WorkbenchStepKey) => {
  if (old.value) return key === 'signed' || !PAPER.includes(key as never);
  return PAPER.includes(key as never) || props.order.status !== 'DRAFT';
};

/** 步骤名下面那行：办到几成、等几天，办完的是什么时间 */
const said = ({ note, on }: WorkbenchStep) =>
  [note, on && (on.length > 10 ? formatDateTime(on) : formatDate(on))].filter(Boolean).join(' ');

const shown = ref<WorkbenchStepKey>();
const visible = computed({
  get: () => Boolean(shown.value),
  set: open => {
    if (!open) shown.value = undefined;
  }
});
const title = computed(() =>
  shown.value === 'ship' ? '出货记录' : (STEPS.find(step => step.key === shown.value)?.label ?? '')
);
const paperStep = computed(() => (['supplier', 'contract'] as const).find(key => key === shown.value));
const contractCheck = useTemplateRef<InstanceType<typeof ContractCheck>>('contractCheck');
/** 盖章、审核是同一张：左边图，右边对着看 */
function look(key: WorkbenchStepKey) {
  if (key === 'signed' || key === 'review') contractCheck.value?.open();
  else shown.value = key;
}
const moneyStep = computed(() => (['pay', 'ship', 'invoice'] as const).find(key => key === shown.value));

const applyDialog = useTemplateRef<InstanceType<typeof ApplyDialog>>('applyDialog');
const recordDialog = useTemplateRef<InstanceType<typeof RecordDialog>>('recordDialog');
function apply(kind: Exclude<PaymentKind, 'SAMPLE'>) {
  const { available } = props.order.money;
  const wanted =
    kind === 'DEPOSIT' ? Math.min(Number(props.order.deposit_amount), Number(available)) : Number(available);
  applyDialog.value?.open({
    title: kind === 'DEPOSIT' ? '申请定金' : '申请尾款',
    amount: wanted.toFixed(2),
    limit: available,
    facts: [
      { label: '单号', text: props.order.order_no },
      { label: '付款方式', text: paymentTermOf(props.order) },
      { label: '收款单位', text: props.order.supplier_name, wide: true },
      { label: '合同应付', text: yuan(props.order.money.payable) },
      { label: '已付', text: yuan(props.order.money.paid) }
    ],
    hasAccount: props.order.has_account,
    done: '已提交，等审批。',
    submit: async (body, key) => emit('changed', await applyOrderPayment(props.order.id, { ...body, kind }, key))
  });
}
const paymentDialog = useTemplateRef<InstanceType<typeof PaymentDialog>>('paymentDialog');
/** 批完、付完，这张订单也要是新的 */
const refresh = async () => emit('changed', await fetchBizOrder(props.order.id));
/** 轮到我批的、等我付的，一笔一项 */
const paymentActions = computed<MenuItem[]>(() =>
  props.order.payments.flatMap((row): MenuItem[] => {
    if (row.allowed_actions.includes('approve'))
      return [{ key: `approve${row.id}`, label: `审批${row.kind_label}`, run: () => paymentDialog.value?.open(row) }];
    if (row.allowed_actions.includes('pay'))
      return [{ key: `pay${row.id}`, label: `登记付${row.kind_label}`, run: () => paymentDialog.value?.open(row) }];
    return [];
  })
);
const record = (kind: RecordKind) => recordDialog.value?.open(kind);
/** 登记完出货，就看着出货记录：累计多少、还差多少 */
function recorded(result: Versioned<OrderDetail>, kind: RecordKind) {
  emit('changed', result);
  if (kind === 'shipment') shown.value = 'ship';
}

const signedLabel = computed(() => {
  if (old.value) return '存盖章合同';
  return props.order.review.status === 'PENDING' ? '换盖章合同' : '上传盖章合同';
});
/** 现在能办的，照流程的先后排；不能办的不列 */
const actions = computed<MenuItem[]>(() => {
  const { order } = props;
  const latest = order.contracts[0];
  const live = order.status === 'ACTIVE';
  const rows: (MenuItem & { when: boolean })[] = [
    {
      key: 'supplier',
      label: '选供应商',
      when: can('choose_supplier') && !order.supplier,
      run: () => emit('supplier')
    },
    {
      key: 'generate',
      label: latest ? '重新生成合同' : '生成合同',
      when: can('generate') && Boolean(order.supplier) && (!latest || order.contract_outdated),
      run: () => emit('generate')
    },
    { key: 'review', label: '审核盖章合同', when: can('review_approve'), run: () => look('review') },
    { key: 'signed', label: signedLabel.value, when: can('submit_review'), run: () => look('signed') },
    ...paymentActions.value.map(row => ({ ...row, when: true })),
    { key: 'deposit', label: '申请定金', when: canApplyDeposit(order), run: () => apply('DEPOSIT') },
    { key: 'balance', label: '申请尾款', when: canApply(order), run: () => apply('BALANCE') },
    { key: 'shipment', label: '登记出货', when: can('record'), run: () => record('shipment') },
    { key: 'shipments', label: '出货记录', when: order.shipments.length > 0, run: () => look('ship') },
    { key: 'invoice', label: '登记发票', when: can('record') && order.taxed, run: () => record('invoice') },
    { key: 'adjustment', label: '扣款、加款', when: can('record') && live, run: () => record('adjustment') },
    {
      key: 'refund',
      label: '供应商退款',
      when: can('refund') && Number(order.money.paid) > 0,
      run: () => record('refund')
    }
  ];
  return rows.filter(row => row.when);
});
/** 正看着的这一步能办的，放在窗口底下 */
const HERE: Partial<Record<WorkbenchStepKey, string[]>> = {
  supplier: ['supplier'],
  contract: ['generate'],
  pay: ['deposit', 'balance', 'adjustment', 'refund'],
  ship: ['shipment'],
  invoice: ['invoice']
};
const here = computed(() =>
  actions.value
    .filter(row => shown.value && HERE[shown.value]?.includes(row.key))
    .map(row => ({
      ...row,
      run: () => {
        // 去页面上办的，先把窗口关掉
        if (paperStep.value) shown.value = undefined;
        row.run();
      }
    }))
);
const downloads = computed<MenuItem[]>(() => {
  const latest = props.order.contracts[0];
  if (!latest || !can('download')) return [];
  return [
    { key: 'pdf', label: '下载合同 PDF', run: () => emit('download', latest.version_number, 'pdf') },
    { key: 'xlsx', label: '下载合同 Excel', run: () => emit('download', latest.version_number, 'xlsx') }
  ];
});
defineExpose({ actions, downloads });
</script>

<template>
  <ol v-if="line" class="flow" aria-label="走到哪一步">
    <li
      v-for="step in STEPS"
      :key="step.key"
      :class="{ 'is-reached': order.steps[step.key].state === 'done' }"
      :aria-current="order.steps[step.key].state === 'now' && 'step'"
    >
      <button type="button" :disabled="!viewable(step.key)" @click="look(step.key)">
        <StepMark :step="{ ...order.steps[step.key], note: '' }" />
        <span class="name">{{ step.label }}</span>
        <small :class="{ 'is-late': order.steps[step.key].late }">{{ said(order.steps[step.key]) }}</small>
      </button>
    </li>
  </ol>

  <AppWindowDialog v-model="visible" :title="`${title} ${order.order_no}`" :width="shown === 'pay' ? 880 : 640">
    <FlowSlip
      v-if="paperStep"
      :only="paperStep"
      :order="order"
      :busy="busy"
      @download="(version, kind) => emit('download', version, kind)"
    />
    <OrderProgress
      v-if="moneyStep"
      :only="moneyStep"
      :order="order"
      @changed="emit('changed', $event)"
      @open="paymentDialog?.open($event)"
    />
    <template #footer>
      <ElButton v-for="row in here" :key="row.key" @click="row.run()">{{ row.label }}</ElButton>
      <ElButton @click="visible = false">关闭</ElButton>
    </template>
  </AppWindowDialog>
  <ContractCheck
    ref="contractCheck"
    :order="order"
    :etag="etag"
    @changed="emit('changed', $event)"
    @stale="emit('stale')"
  />
  <ApplyDialog ref="applyDialog" />
  <PaymentDialog ref="paymentDialog" @saved="refresh" />
  <RecordDialog ref="recordDialog" :order="order" @saved="recorded" />
</template>

<style scoped lang="scss">
.flow {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  margin: 12px -16px -12px;
  border-top: 1px solid var(--erp-color-border);
}

.flow li {
  position: relative;

  // 办完的那一步把线带到下一步
  + li::before {
    position: absolute;
    top: 21px;
    right: calc(50% + 14px);
    width: calc(100% - 28px);
    height: 2px;
    background: var(--erp-color-border);
    content: '';
  }

  &.is-reached + li::before {
    background: var(--erp-color-brand);
  }
}

.flow button {
  display: grid;
  width: 100%;
  height: 100%;
  min-height: 74px;
  align-content: start;
  justify-items: center;
  padding: 12px 4px 8px;
  background: transparent;
  color: inherit;
  cursor: pointer;

  &:hover:not(:disabled) .name {
    color: var(--erp-color-selected-text);
    text-decoration: underline;
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &:disabled {
    cursor: default;
  }
}

.name {
  margin-top: 2px;
  line-height: 20px;
}

[aria-current] .name {
  font-weight: 600;
}

small {
  min-height: 18px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 18px;

  &.is-late {
    color: var(--erp-color-danger);
  }
}
</style>
