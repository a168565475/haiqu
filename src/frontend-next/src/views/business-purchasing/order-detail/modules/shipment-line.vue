<script setup lang="ts">
import { computed } from 'vue';
import { formatDate, formatQuantity } from '@/utils/format';
import type { OrderDetail } from '@/types/businessPurchasing';
import { today } from '../../shared/payment-status';
import SlipCell from '../../shared/slip-cell.vue';
import SlipSheet from '../../shared/slip-sheet.vue';

/** 出货记录：哪天出了多少、出到第几个，和交期排在一条时间轴上 */
type Shipment = OrderDetail['shipments'][number];
const props = defineProps<{ order: OrderDetail; removable?: boolean }>();
const emit = defineEmits<{ remove: [row: Shipment] }>();

const total = computed(() => props.order.totals.quantity);
const left = computed(() => total.value - props.order.row.shipped);

interface Mark {
  key: string;
  on: string;
  shipment?: Shipment;
  /** 出完这一次，一共出了多少 */
  sum?: number;
  /** 交期那天该出多少、还差多少 */
  due?: { name: string; quantity: number; left: number };
}
const marks = computed<Mark[]>(() => {
  const { shipments, batch_progress: batches, row } = props.order;
  let sum = 0;
  const shipped = shipments.map(shipment => {
    sum += shipment.quantity;
    return { key: shipment.id, on: shipment.shipped_on, shipment, sum };
  });
  const dues = batches.length
    ? batches.map((batch, index) => ({
        key: batch.id,
        on: batch.delivery_on,
        due: { name: `第 ${index + 1} 批交期`, quantity: batch.quantity, left: batch.quantity - batch.shipped }
      }))
    : [{ key: 'due', on: row.delivery_on, due: { name: '交期', quantity: total.value, left: left.value } }];
  // 同一天的，出货在前、交期在后
  return [...shipped, ...dues.filter((mark): mark is typeof mark & { on: string } => Boolean(mark.on))].sort((a, b) =>
    a.on.localeCompare(b.on)
  );
});
const isLate = ({ on, due }: Mark) => Boolean(due && due.left > 0 && on < today());
const minor = ({ batch, note, by }: Shipment) =>
  [batch && `第 ${batch} 批`, note, by && `${by}登记`].filter(Boolean).join('，');
</script>

<template>
  <SlipSheet label="出货">
    <SlipCell label="订单数量">{{ formatQuantity(total) }}</SlipCell>
    <SlipCell label="已出">{{ formatQuantity(order.row.shipped) }}</SlipCell>
    <SlipCell :label="left < 0 ? '多出' : '还差'" wide>
      <strong :class="{ 'is-off': left < 0 }">{{ formatQuantity(Math.abs(left)) }}</strong>
    </SlipCell>
  </SlipSheet>
  <p v-if="!order.shipments.length" class="none">还没出过货</p>
  <ol v-if="marks.length" class="line" aria-label="出货记录">
    <li v-for="mark in marks" :key="mark.key" :class="{ 'is-due': mark.due, 'is-late': isLate(mark) }">
      <time>{{ formatDate(mark.on) }}</time>
      <div v-if="mark.shipment" class="what">
        <p>
          <strong>出 {{ formatQuantity(mark.shipment.quantity) }}</strong>
          <span>累计 {{ formatQuantity(mark.sum) }}</span>
        </p>
        <p v-if="minor(mark.shipment)" class="minor">{{ minor(mark.shipment) }}</p>
      </div>
      <p v-else-if="mark.due" class="what">
        {{ mark.due.name }}，要出 {{ formatQuantity(mark.due.quantity) }}，{{
          mark.due.left > 0 ? `还差 ${formatQuantity(mark.due.left)}` : '出齐了'
        }}
      </p>
      <ElButton
        v-if="mark.shipment && removable"
        size="small"
        aria-label="删掉这次出货"
        @click="emit('remove', mark.shipment)"
      >
        删除
      </ElButton>
    </li>
  </ol>
</template>

<style scoped lang="scss">
strong {
  font-size: 16px;
  font-weight: 600;
}

.is-off,
.is-late .what {
  color: var(--erp-color-danger);
}

.none,
.minor {
  color: var(--erp-color-text-secondary);
}

.line {
  font-variant-numeric: tabular-nums;
  line-height: 22px;
}

li {
  position: relative;
  display: grid;
  align-items: start;
  gap: 24px;
  grid-template-columns: 84px minmax(0, 1fr) auto;
  padding: 8px 0;

  // 一条线从第一次穿到最后，每次一个点
  &::before {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 95px;
    width: 2px;
    background: var(--erp-color-border-strong);
    content: '';
  }

  &:first-child::before {
    top: 19px;
  }

  &:last-child::before {
    bottom: calc(100% - 19px);
  }

  &::after {
    position: absolute;
    top: 14px;
    left: 91px;
    width: 10px;
    height: 10px;
    border: 2px solid var(--erp-color-brand);
    border-radius: 50%;
    background: var(--erp-color-brand);
    content: '';
  }

  // 交期是空心的，不是出货
  &.is-due::after {
    border-color: var(--erp-color-border-strong);
    background: var(--erp-color-surface);
  }

  &.is-late::after {
    border-color: var(--erp-color-danger);
  }
}

time {
  color: var(--erp-color-text-secondary);
}

.what span {
  margin-left: 16px;
}
</style>
