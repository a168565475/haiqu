<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrder, FinishedPeriodKey } from '@/types/finishedOverview';
import { compactDay, dispatchGroups, overviewOutboundQuery } from '../use-finished-overview';
import OrderLine from './order-line.vue';

const props = defineProps<{
  period: FinishedPeriodKey;
  today: string;
  orders: FinishedOverviewOrder[];
  canOutbound: boolean;
  canEditLegacy: boolean;
}>();

const emit = defineEmits<{
  outbound: [order: FinishedOverviewOrder];
  editLegacy: [order: FinishedOverviewOrder];
}>();

const groups = computed(() => dispatchGroups(props.period, props.orders));
// 同一段里固定两个楼层的位置，其他楼层仍在该行自然换行。
const floorColumns = computed(() => {
  const names = props.orders.flatMap(order => order.places.map(place => place.zone));
  return [...new Set(names)].sort().slice(0, 2);
});
const outbound = (order: FinishedOverviewOrder) =>
  props.canOutbound && order.stock > 0 && Boolean(overviewOutboundQuery(order));
const editable = (order: FinishedOverviewOrder) => props.canEditLegacy && Boolean(order.legacy_id);
const actionWidth = computed(() => (props.orders.some(outbound) ? 44 : 0) + (props.orders.some(editable) ? 56 : 0));
</script>

<template>
  <div
    v-if="orders.length"
    class="dispatch"
    :class="{ undated: period === 'undated' }"
    :style="{ '--actions': `${actionWidth}px` }"
  >
    <div class="column-head" aria-hidden="true">
      <span v-if="period !== 'undated'">出货日</span>
      <span class="identity">单号 / 品名</span>
      <span>还要出</span>
      <span>在库</span>
      <span>还差</span>
      <span class="places-heading">在哪</span>
    </div>
    <div v-for="group in groups" :key="group.label" class="order-group">
      <h3 v-if="group.label" class="group-title">
        {{ group.label }}
        <b>{{ formatQuantity(group.count) }} 张</b>
      </h3>
      <div v-for="day in group.days" :key="day.date || 'undated'" class="day">
        <div v-if="period !== 'undated'" class="date">
          <time v-if="day.date" :datetime="day.date" :title="day.date">
            <span v-if="day.date === today">今天</span>
            <span v-else-if="day.date.slice(0, 4) !== today.slice(0, 4)">{{ day.date.slice(0, 4) }} 年</span>
            {{ compactDay(day.date) }}
          </time>
          <span v-else>—</span>
          <template v-if="day.orders.length > 1">
            <span>{{ formatQuantity(day.orders.length) }} 张</span>
            <span>{{ formatQuantity(day.need) }} 件</span>
          </template>
        </div>
        <div class="day-orders">
          <OrderLine
            v-for="order in day.orders"
            :key="order.key"
            :order="order"
            :floor-columns="floorColumns"
            :outbound="outbound(order)"
            :editable="editable(order)"
            @outbound="emit('outbound', order)"
            @edit-legacy="emit('editLegacy', order)"
          />
        </div>
      </div>
    </div>
  </div>
  <p v-else class="py-32px text-center text-secondary">这段时间没有要出的货</p>
</template>

<style scoped lang="scss">
.dispatch {
  --date: clamp(80px, 9cqi, 136px);
  --qty: clamp(70px, 8cqi, 126px);
  --places: clamp(208px, 25cqi, 440px);
  --indent: clamp(12px, 1.8cqi, 32px);
  --columns: minmax(0, 1fr) repeat(3, var(--qty)) var(--places);
}

.undated {
  --date: 0px;
}

.column-head {
  display: grid;
  grid-template-columns: var(--date) var(--columns);
  align-items: center;
  min-height: 36px;
  padding: 0 calc(var(--gutter) + var(--actions)) 0 var(--gutter);
  border-bottom: 1px solid var(--erp-color-border);
  background: var(--erp-color-surface);
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  text-align: right;

  > :first-child,
  .identity,
  .places-heading {
    text-align: left;
  }

  .identity {
    grid-column: 2;
    padding-left: 20px;
  }

  .places-heading {
    padding-left: var(--indent);
  }
}

.group-title {
  display: flex;
  gap: 8px;
  padding: 8px var(--gutter);
  background: var(--erp-color-subtle);
  font-weight: 600;

  b {
    color: var(--erp-color-text-secondary);
    font-weight: 500;
  }
}

.day {
  display: grid;
  grid-template-columns: var(--date) minmax(0, 1fr);
  padding: 0 var(--gutter);

  + .day {
    border-top: 1px solid var(--erp-color-border);
  }
}

.date {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 12px 6px 8px 0;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  overflow-wrap: anywhere;

  time {
    color: var(--erp-color-text-primary);
    font-size: 16px;
    font-weight: 600;
  }

  time span {
    display: block;
    color: var(--erp-color-selected-text);
    font-size: 12px;
    line-height: 17px;
  }
}

.day-orders {
  min-width: 0;
  grid-column: 2;
}

@container (min-width: 801px) {
  .column-head {
    position: sticky;
    top: var(--period-height);
    z-index: 2;
  }

  .date {
    position: sticky;
    top: calc(var(--period-height) + 36px);
    align-self: start;
  }
}

@container (max-width: 800px) {
  .dispatch {
    --qty: clamp(64px, 11cqi, 80px);
    --places: 0px;
  }

  .places-heading {
    display: none;
  }
}

@container (max-width: 630px) {
  .day {
    display: block;
  }

  .date {
    flex-direction: row;
    align-items: baseline;
    gap: 12px;
    padding-bottom: 0;

    time span {
      display: inline;
    }
  }

  .column-head {
    display: none;
  }
}
</style>
