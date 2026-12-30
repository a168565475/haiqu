<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatAmount, formatQuantity } from '@/utils/format';
import type { BizWorkbench, PlannedBill, PlannedGoods } from '@/types/businessPurchasing';
import { shortDay } from '@/views/workbench/components/workbench-text';
import type { Mark } from '../overview';
import { addDays, timelineOf, wan } from '../overview';

/** 从今天往后的日子轴：上面哪天出多少货，下面哪天付多少钱，中间一条线是过年。until 以前的亮着 */
const props = defineProps<{ data: BizWorkbench; until: string | null; linked: boolean }>();
const router = useRouter();
const line = computed(() => timelineOf(props.data));

const SIDES = { late: '过期', far: '再往后', open: '没定日期' };
const isGoods = (row: PlannedGoods | PlannedBill): row is PlannedGoods => 'quantity' in row;
type AnyMark = Mark<PlannedGoods | PlannedBill>;
const lanes = computed(() => [
  { key: 'goods', label: '出货', marks: line.value.goods as AnyMark[] },
  { key: 'bills', label: '付款', marks: line.value.bills as AnyMark[] }
]);
/** 两边不在轴上的：有才占地方 */
const sides = computed(() => {
  const used = new Set(lanes.value.flatMap(lane => lane.marks.map(mark => mark.side)));
  return {
    before: used.has('late') ? (['late'] as const) : [],
    after: (['far', 'open'] as const).filter(key => used.has(key))
  };
});
const lit = (mark: AnyMark) =>
  props.until === null || mark.side === 'late' || (mark.on !== null && mark.on <= props.until);
/** 亮的那一段铺到哪 */
const reach = computed(() => {
  if (props.until === null) return 100;
  const { as_of: today } = props.data;
  const days = (Date.parse(props.until) - Date.parse(today)) / 86_400_000 + 1;
  return Math.min(Math.max((days / (line.value.days + 1)) * 100, 0), 100);
});
/** 只给最高的几根写数，离得太近的不写 */
function labelled(marks: AnyMark[]) {
  const chosen: AnyMark[] = [];
  for (const mark of marks.filter(row => row.at !== null).sort((a, b) => b.amount - a.amount)) {
    if (chosen.length < 4 && chosen.every(row => Math.abs(row.at! - mark.at!) > 7)) chosen.push(mark);
  }
  return new Set(chosen.map(mark => mark.key));
}
const labels = computed(() => lanes.value.map(lane => labelled(lane.marks)));
const LISTED = 8;
const quantityOf = (mark: AnyMark) => mark.rows.reduce((sum, row) => sum + (isGoods(row) ? row.quantity : 0), 0);
const titleOf = (mark: AnyMark) => (mark.side ? SIDES[mark.side] : shortDay(mark.on!));
const spoken = (lane: string, mark: AnyMark) => `${titleOf(mark)}${lane}，${formatAmount(String(mark.amount), '')}`;
/** 点一根，看那天交货的是哪几张 */
function open(mark: AnyMark) {
  if (!props.linked) return;
  if (mark.rows.length === 1) router.push({ name: 'biz-order-detail', params: { orderId: mark.rows[0].order } });
  else if (mark.on && isGoods(mark.rows[0]))
    router.push({ name: 'biz-orders', query: { delivery_from: mark.on, delivery_to: mark.on } });
  else if (mark.side === 'late')
    router.push({
      name: 'biz-orders',
      query: { delivery_from: '2020-01-01', delivery_to: addDays(props.data.as_of, -1) }
    });
}
</script>

<template>
  <div class="timeline" role="group" aria-label="哪天出货、哪天付款">
    <div class="lane-names" aria-hidden="true">
      <span>
        <i></i>
        出货
      </span>
      <span class="is-bills">
        <i></i>
        付款
      </span>
    </div>

    <div v-for="side in sides.before" :key="side" class="side is-late">
      <template v-for="lane in lanes" :key="lane.key">
        <div class="half" :class="`is-${lane.key}`">
          <template v-for="mark in lane.marks" :key="mark.key">
            <ElTooltip v-if="mark.side === side" placement="top" :show-after="80">
              <template #content>
                <p class="font-600">{{ titleOf(mark) }}{{ lane.label }} {{ formatAmount(String(mark.amount), '¥') }}</p>
                <p v-for="(row, index) in mark.rows.slice(0, LISTED)" :key="index">
                  {{ row.order_no }} {{ row.supplier_name }} {{ wan(Number(row.amount)) }}
                </p>
              </template>
              <button type="button" class="bar" :aria-label="spoken(lane.label, mark)" @click="open(mark)">
                <span class="value">{{ wan(mark.amount) }}</span>
                <i :style="{ height: `${mark.height * 0.84}%` }"></i>
              </button>
            </ElTooltip>
          </template>
        </div>
      </template>
      <span class="tick">{{ SIDES[side] }}</span>
    </div>

    <div class="axis">
      <span class="reach" :style="{ width: `${reach}%` }"></span>
      <span v-if="line.newYear !== null" class="new-year" :style="{ left: `${line.newYear}%` }"><b>过年</b></span>
      <template v-for="(lane, index) in lanes" :key="lane.key">
        <div class="half" :class="`is-${lane.key}`">
          <template v-for="mark in lane.marks" :key="mark.key">
            <ElTooltip v-if="mark.at !== null" placement="top" :show-after="80">
              <template #content>
                <p class="font-600">
                  {{ titleOf(mark) }} {{ lane.label }} {{ formatAmount(String(mark.amount), '¥') }}
                </p>
                <p v-if="quantityOf(mark)">数量 {{ formatQuantity(quantityOf(mark)) }}</p>
                <p v-for="(row, at) in mark.rows.slice(0, LISTED)" :key="at">
                  {{ row.order_no }} {{ row.supplier_name }}
                  {{ isGoods(row) ? formatQuantity(row.quantity) : row.deposit ? '定金' : '' }}
                  {{ wan(Number(row.amount)) }}
                </p>
                <p v-if="mark.rows.length > LISTED">还有 {{ mark.rows.length - LISTED }} 笔</p>
              </template>
              <button
                type="button"
                class="bar"
                :class="{ 'is-lit': lit(mark) }"
                :style="{ left: `${mark.at}%` }"
                :aria-label="spoken(lane.label, mark)"
                @click="open(mark)"
              >
                <span v-if="labels[index].has(mark.key)" class="value">{{ wan(mark.amount) }}</span>
                <i :style="{ height: `${mark.height * 0.84}%` }"></i>
              </button>
            </ElTooltip>
          </template>
        </div>
      </template>
      <span class="tick is-today">今天</span>
      <span v-for="month in line.months" :key="month.label" class="tick" :style="{ left: `${month.at}%` }">
        {{ month.label }}
      </span>
    </div>

    <div v-for="side in sides.after" :key="side" class="side">
      <template v-for="lane in lanes" :key="lane.key">
        <div class="half" :class="`is-${lane.key}`">
          <template v-for="mark in lane.marks" :key="mark.key">
            <ElTooltip v-if="mark.side === side" placement="top" :show-after="80">
              <template #content>
                <p class="font-600">
                  {{ titleOf(mark) }} {{ lane.label }} {{ formatAmount(String(mark.amount), '¥') }}
                </p>
                <p v-for="(row, at) in mark.rows.slice(0, LISTED)" :key="at">
                  {{ row.order_no }} {{ row.supplier_name }} {{ wan(Number(row.amount)) }}
                </p>
              </template>
              <button
                type="button"
                class="bar"
                :class="{ 'is-lit': lit(mark) }"
                :aria-label="spoken(lane.label, mark)"
                @click="open(mark)"
              >
                <span class="value">{{ wan(mark.amount) }}</span>
                <i :style="{ height: `${mark.height * 0.84}%` }"></i>
              </button>
            </ElTooltip>
          </template>
        </div>
      </template>
      <span class="tick">{{ SIDES[side] }}</span>
    </div>
  </div>
</template>

<style scoped lang="scss">
.timeline {
  --half: 116px;

  display: flex;
  gap: 12px;
  padding: 28px 20px 12px;
}

.lane-names {
  display: grid;
  width: 52px;
  flex: none;
  grid-template-rows: var(--half) 24px var(--half);

  span {
    display: flex;
    align-items: center;
    align-self: end;
    gap: 6px;
    line-height: 20px;

    &.is-bills {
      align-self: start;
      grid-row: 3;
    }
  }

  i {
    width: 8px;
    height: 8px;
    border-radius: 2px;
    background: var(--erp-color-brand);
  }

  .is-bills i {
    background: var(--erp-color-neutral);
  }
}

.axis,
.side {
  position: relative;
  display: grid;
  grid-template-rows: var(--half) 24px var(--half);
}

.axis {
  min-width: 0;
  flex: 1;
}

.side {
  width: 56px;
  flex: none;

  .bar {
    left: 50%;
  }

  .tick {
    left: 50%;
    transform: translateX(-50%);
  }

  &.is-late {
    .tick,
    .value {
      color: var(--erp-color-danger);
    }

    .bar i {
      background: var(--erp-color-danger);
      opacity: 1;
    }
  }
}

.half {
  position: relative;

  &.is-goods {
    border-bottom: 1px solid var(--erp-color-border-strong);
  }

  &.is-bills {
    border-top: 1px solid var(--erp-color-border-strong);
    grid-row: 3;
  }
}

// 一根柱子：看得见的 8 像素，点得到的更宽
.bar {
  position: absolute;
  bottom: 0;
  display: flex;
  width: 18px;
  height: 100%;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  padding: 0;
  background: transparent;
  cursor: pointer;
  transform: translateX(-50%);

  i {
    width: 8px;
    min-height: 2px;
    flex: none;
    border-radius: 3px 3px 0 0;
    background: var(--erp-color-brand);
    opacity: 0.28;
  }

  &.is-lit i {
    opacity: 1;
  }

  &:hover i,
  &:focus-visible i {
    opacity: 1;
    outline: 2px solid var(--erp-color-brand-light-7);
  }
}

.is-bills .bar {
  top: 0;
  bottom: auto;
  flex-direction: column-reverse;

  i {
    border-radius: 0 0 3px 3px;
    background: var(--erp-color-neutral);
  }
}

.value {
  color: var(--erp-color-text-primary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 18px;
  white-space: nowrap;
}

.reach {
  position: absolute;
  top: -16px;
  bottom: 0;
  left: 0;
  background: var(--erp-color-selected);
  opacity: 0.45;
  transition: width 0.2s ease;
}

.new-year {
  position: absolute;
  top: -16px;
  bottom: 0;
  border-left: 1px solid var(--erp-color-danger);

  b {
    position: absolute;
    top: -2px;
    left: 6px;
    color: var(--erp-color-danger);
    font-size: 12px;
    font-weight: 600;
    line-height: 18px;
    white-space: nowrap;
  }
}

.tick {
  position: absolute;
  top: calc(var(--half) + 2px);
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 20px;
  white-space: nowrap;

  &.is-today {
    left: 0;
    color: var(--erp-color-text-primary);
    font-weight: 600;
  }
}

@media (prefers-reduced-motion: reduce) {
  .reach {
    transition: none;
  }
}
</style>
