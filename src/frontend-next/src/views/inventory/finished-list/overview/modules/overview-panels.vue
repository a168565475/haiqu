<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedGoodsOverview } from '@/types/finishedOverview';
import { boardDay, stockBands, summarizeZones } from '../board';
import MonthlyChart from './monthly-chart.vue';
import PieceCount from './piece-count.vue';

const props = defineProps<{ data: FinishedGoodsOverview; leftoverCount: number }>();
const emit = defineEmits<{ openOld: []; openOutbound: [id: string] }>();

const bands = computed(() => stockBands(props.data.stock));
const floors = computed(() => summarizeZones(props.data.stock.places));
const shipped = computed(() => props.data.shipped);

function shortName(products: string) {
  return products.includes('、') ? `${products.split('、')[0]} 等` : products;
}
</script>

<template>
  <div class="board-panels">
    <section class="board-panel" aria-label="库存">
      <header>
        <h2>库存</h2>
        <PieceCount class="stock-total" prefix="共" :value="data.stock.total" />
      </header>
      <div class="stock-bands" aria-hidden="true">
        <i v-for="band in bands" :key="band.label" :style="{ flexGrow: band.quantity }"></i>
      </div>
      <dl class="stock-legend">
        <div v-for="band in bands" :key="band.label">
          <dt>
            <i aria-hidden="true"></i>
            {{ band.label }}
          </dt>
          <dd><PieceCount :value="band.quantity" /></dd>
        </div>
      </dl>
      <div class="stock-floors">
        <div v-for="floor in floors" :key="floor.zone">
          <span>{{ floor.zone }}</span>
          <PieceCount :value="floor.quantity" />
        </div>
      </div>

      <header class="panel-subheading">
        <h3>放得最久最多的</h3>
        <button type="button" class="old-entry" aria-haspopup="dialog" @click="emit('openOld')">
          做完没出的旧单，共 {{ formatQuantity(leftoverCount) }} 单
        </button>
      </header>
      <div v-for="row in data.old_stock.slice(0, 6)" :key="row.key" class="panel-row">
        <span class="panel-product" :title="[row.products, row.number].filter(Boolean).join(' ')">
          <span v-if="row.products" class="panel-name">{{ shortName(row.products) }}</span>
          <span :class="{ 'panel-order': row.products }">{{ row.number }}</span>
        </span>
        <PieceCount class="panel-number" :value="row.quantity" />
        <span class="panel-when">放了 {{ row.days }} 天</span>
      </div>
      <p v-if="!data.old_stock.length">没有</p>
    </section>

    <section v-if="shipped" class="board-panel" aria-label="已出库">
      <header><h2>已出库</h2></header>
      <dl class="shipped-totals">
        <div>
          <dt>今天</dt>
          <dd><PieceCount :value="shipped.today" /></dd>
        </div>
        <div>
          <dt>这周</dt>
          <dd><PieceCount :value="shipped.week" /></dd>
        </div>
        <div>
          <dt>这个月</dt>
          <dd><PieceCount :value="shipped.month" /></dd>
        </div>
      </dl>
      <MonthlyChart :months="shipped.months" :current-month="data.as_of.slice(0, 7)" />
      <header class="panel-subheading"><h3>最近出库</h3></header>
      <button
        v-for="row in shipped.recent.slice(0, 6)"
        :key="row.id"
        type="button"
        class="panel-row"
        :title="[row.products, row.order, row.number].filter(Boolean).join(' ')"
        @click="emit('openOutbound', row.id)"
      >
        <span class="panel-product">
          <span v-if="row.products" class="panel-name">{{ row.products }}</span>
          <span :class="{ 'panel-order': row.products }">{{ row.order || row.number }}</span>
        </span>
        <PieceCount class="panel-number" :value="row.quantity" />
        <span class="panel-when">{{ boardDay(row.date, data.as_of, '出的') }}</span>
      </button>
      <p v-if="!shipped.recent.length">没有</p>
    </section>
  </div>
</template>

<style scoped lang="scss">
.board-panels {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.board-panel {
  --age-recent: var(--erp-color-brand-light-7);
  --age-middle: color-mix(in srgb, var(--erp-color-warning-border) 72%, var(--erp-color-warning));
  --age-old: color-mix(in srgb, var(--erp-color-warning) 76%, var(--erp-color-danger));

  container-type: inline-size;
  padding: 20px;
  border: 1px solid var(--erp-color-border);
  border-radius: 14px;
  background: var(--erp-color-surface);

  &:only-child {
    grid-column: 1 / -1;
  }

  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px 8px;
    margin-bottom: 16px;
  }

  h2 {
    font-size: 17px;
    font-weight: 600;
  }

  dl {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  dt,
  p {
    color: var(--erp-color-text-muted);
    font-size: 13px;
  }

  dd,
  .stock-total {
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }

  .panel-subheading {
    margin: 20px 0 4px;

    h3 {
      font-size: 15px;
      font-weight: 600;
    }
  }
}

.stock-bands {
  display: flex;
  height: 28px;
  gap: 3px;

  i {
    border-radius: 6px;
  }
}

.stock-bands > i,
.stock-legend > div {
  &:first-child {
    --band-color: var(--age-recent);
  }

  &:nth-child(2) {
    --band-color: var(--age-middle);
  }

  &:last-child {
    --band-color: var(--age-old);
  }
}

.stock-bands i,
.stock-legend i {
  background: var(--band-color);
}

.stock-legend {
  margin: 12px 0 18px;

  dt {
    display: flex;
    align-items: center;
    gap: 7px;
  }

  i {
    width: 11px;
    height: 11px;
    flex: none;
    border-radius: 3px;
  }

  dd {
    font-size: 18px;
  }
}

.stock-floors {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;

  div {
    display: flex;
    flex: 1 1 130px;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 6px;
    padding: 10px 14px;
    border-radius: 9px;
    background: var(--erp-color-info-soft);
    color: var(--erp-color-info);
    white-space: nowrap;
  }

  .piece-count {
    font-size: 20px;
    font-weight: 700;
  }
}

@container (width < 590px) {
  .stock-floors:has(> :nth-child(3)) {
    gap: 6px;

    div {
      flex-basis: auto;
      column-gap: 4px;
      padding-inline: 6px;
      font-size: 12px;
    }

    .piece-count {
      font-size: clamp(14px, 3.4cqi, 20px);
    }
  }
}

.old-entry {
  color: var(--erp-color-info);
  font-weight: 600;

  &:hover {
    text-decoration: underline;
  }
}

.shipped-totals {
  margin-bottom: 16px;
}

.panel-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 88px 90px;
  align-items: baseline;
  gap: 12px;
  padding: 9px 0;

  + .panel-row {
    border-top: 1px solid var(--erp-color-border);
  }

  .panel-number {
    text-align: right;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
}

button.panel-row {
  width: 100%;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.panel-product {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 4px;
  font-weight: 600;
}

.panel-name {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.panel-order,
.panel-when {
  flex: none;
  color: var(--erp-color-text-muted);
  font-size: 13px;
  font-weight: 400;
  white-space: nowrap;
}

.panel-when {
  text-align: right;
}

@container (width < 680px) {
  .board-panels {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (width < 380px) {
  .board-panel dl {
    gap: 8px;
  }

  .board-panel dd {
    font-size: min(18px, 5cqi);
  }

  .panel-row,
  button.panel-row {
    gap: 6px;
  }
}
</style>
