<script setup lang="ts" generic="Row extends WorkbenchOrder">
import type { RouteLocationRaw } from 'vue-router';
import { formatQuantity } from '@/utils/format';
import type { WorkbenchOrder } from '@/types/businessPurchasing';

/** 一列订单：上面是哪一类、几张，下面一张一条，点了进那张单子 */
withDefaults(
  defineProps<{
    title: string;
    count: number;
    rows: Row[];
    to?: RouteLocationRaw;
    urgent?: boolean;
    /** 点一条去哪；不给就进订单详情 */
    link?: (row: Row) => RouteLocationRaw;
  }>(),
  {
    to: undefined,
    link: (row: Row) => ({ name: 'biz-order-detail', params: { orderId: row.id } })
  }
);
defineSlots<Partial<Record<'note' | 'mark' | 'side', (props: { row: Row }) => unknown>>>();
</script>

<template>
  <section class="order-column" :class="{ 'is-urgent': urgent && count }" :aria-label="title">
    <h3>
      <RouterLink v-if="to && count" :to="to">{{ title }}</RouterLink>
      <template v-else>{{ title }}</template>
      <b :class="{ 'is-zero': !count }">{{ count }}</b>
    </h3>
    <ul>
      <li v-for="row in rows" :key="row.id">
        <RouterLink :to="link(row)">
          <span>
            <strong>{{ row.order_no || '没填订单号' }}</strong>
            <small><slot name="note" :row="row" /></small>
            <b class="mark"><slot name="mark" :row="row" /></b>
          </span>
          <span class="is-minor">
            <span class="what" :title="`${row.supplier_name} ${row.product_name}`">
              {{ row.supplier_name }} {{ row.product_name }}
              <template v-if="row.quantity">{{ formatQuantity(row.quantity) }}</template>
            </span>
            <span class="side"><slot name="side" :row="row" /></span>
          </span>
        </RouterLink>
      </li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
.order-column {
  min-width: 0;
  border-left: 1px solid var(--erp-color-border);
}

h3 {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 10px 14px 6px 16px;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
  font-weight: 400;
  line-height: 24px;

  a:hover {
    color: var(--erp-color-selected-text);
    text-decoration: underline;
  }

  b {
    color: var(--erp-color-text-primary);
    font-size: 20px;
    font-weight: 600;
  }

  .is-zero {
    color: var(--erp-color-text-muted);
    font-weight: 400;
  }
}

.is-urgent :is(b, .mark) {
  color: var(--erp-color-danger);
}

ul {
  max-height: 316px;
  overflow: auto;
  padding-bottom: 6px;
  // 滚动条的位置一直留着，右边的天数各列才对得齐
  scrollbar-gutter: stable;
}

li a {
  display: block;
  padding: 7px 4px 7px 16px;
  line-height: 20px;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  > span {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }
}

strong,
.what {
  overflow: hidden;
  min-width: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

strong {
  flex-shrink: 0;
  max-width: 100%;
  font-weight: 500;
}

.mark,
.side {
  margin-left: auto;
  white-space: nowrap;
}

.mark {
  font-weight: 600;
}

small,
.is-minor {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  white-space: nowrap;
}
</style>
