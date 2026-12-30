<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOldStock, FinishedOverviewStock } from '@/types/finishedOverview';
import { OLD_STOCK_REASONS } from '../use-finished-overview';
import OverviewList from './overview-list.vue';

const props = defineProps<{ stock: FinishedOverviewStock; oldStock: FinishedOverviewOldStock[] }>();

// 接口只返回压货最多的一部分单，比例以仓库总数计算。
const oldShare = computed(() => {
  const { total, old } = props.stock;
  return total ? (old / total).toLocaleString('zh-CN', { style: 'percent', maximumFractionDigits: 1 }) : '';
});
</script>

<template>
  <section class="inventory" aria-label="库存放了多久">
    <header>
      <h2>库存放了多久</h2>
      <template v-if="stock.total">
        <span>
          在库
          <b>{{ formatQuantity(stock.total) }}</b>
          件
        </span>
        <p class="zones">
          <span v-for="floor in stock.places" :key="floor.zone">
            {{ floor.zone }}
            <b>{{ formatQuantity(floor.quantity) }}</b>
          </span>
        </p>
      </template>
    </header>
    <div v-if="stock.total" class="profile">
      <div class="older">
        <b>{{ oldShare }}</b>
        <span>
          放了 90 天以上
          <strong>{{ formatQuantity(stock.old) }} 件</strong>
        </span>
      </div>
      <div class="ages">
        <div class="distribution" aria-hidden="true">
          <i v-for="age in stock.ages" :key="age.key" :data-age="age.key" :style="{ flexGrow: age.quantity }"></i>
        </div>
        <dl>
          <div v-for="age in stock.ages" :key="age.key" :data-age="age.key">
            <dt>{{ age.name }}</dt>
            <dd>{{ formatQuantity(age.quantity) }}</dd>
          </div>
        </dl>
      </div>
    </div>
    <p v-else class="py-16px text-center text-secondary">现在没有在库成品</p>

    <OverviewList v-slot="{ visible }" title="压得最多的" :rows="oldStock" empty="没有放了 90 天以上的库存">
      <ol>
        <li v-for="row in visible" :key="row.key" class="old-line">
          <b>{{ row.number }}</b>
          <span class="products">{{ row.products || '—' }}</span>
          <span>{{ row.zones || '—' }}</span>
          <span>放了 {{ formatQuantity(row.days) }} 天</span>
          <span class="text-secondary">{{ OLD_STOCK_REASONS[row.reason] }}</span>
          <b class="amount">{{ formatQuantity(row.quantity) }} 件</b>
        </li>
      </ol>
    </OverviewList>
  </section>
</template>

<style scoped lang="scss">
.inventory {
  padding: 14px var(--gutter) 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

header,
.zones {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 18px;
  color: var(--erp-color-text-secondary);
}

h2,
b,
strong {
  color: var(--erp-color-text-primary);
  font-weight: 600;
}

h2 {
  font-size: 17px;
  line-height: 26px;
}

header b {
  margin-left: 4px;
  font-size: 15px;
}

.zones {
  margin-left: auto;
}

.profile {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 14px clamp(24px, 5cqi, 80px);
  padding: 18px 0;
  border-bottom: 1px solid var(--erp-color-border);
}

.older {
  display: flex;
  align-items: center;
  gap: 14px;
  color: var(--erp-color-text-secondary);

  b {
    color: var(--erp-color-warning);
    font-size: clamp(28px, 3cqi, 42px);
    line-height: 1.2;
  }

  strong {
    display: block;
    font-size: 16px;
    line-height: 24px;
  }
}

[data-age='30'] {
  --fill: var(--erp-color-brand-light-5);
}

[data-age='90'] {
  --fill: var(--erp-color-brand);
}

[data-age='180'] {
  --fill: var(--erp-color-warning-border);
}

[data-age='365'] {
  --fill: color-mix(in srgb, var(--erp-color-warning) 60%, var(--erp-color-warning-border));
}

[data-age='more'] {
  --fill: var(--erp-color-warning);
}

.distribution {
  display: flex;
  height: 12px;
  overflow: hidden;
  border-radius: 4px;

  i {
    background: var(--fill);
  }
}

dl {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px 12px;
  margin-top: 10px;
}

dt {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;

  &::before {
    width: 8px;
    height: 8px;
    border-radius: 2px;
    background: var(--fill);
    content: '';
  }
}

dd {
  padding-left: 14px;
  font-size: 15px;
  font-weight: 600;
}

.old-line {
  display: grid;
  grid-template-columns: minmax(80px, 0.8fr) minmax(0, 4fr) minmax(134px, 1.4fr) 100px 94px 90px;
  align-items: baseline;
  gap: 4px 16px;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border-subtle);
  overflow-wrap: anywhere;

  .amount {
    font-size: 14px;
    text-align: right;
  }
}

@container (max-width: 1000px) {
  .old-line {
    grid-template-columns: 80px minmax(0, 1fr) 100px 94px 88px;

    .products {
      grid-area: 2 / 2 / auto / -1;
      color: var(--erp-color-text-secondary);
    }
  }
}

@container (max-width: 780px) {
  .profile {
    grid-template-columns: minmax(0, 1fr);
  }

  .zones {
    margin-left: 0;
  }
}

@container (max-width: 630px) {
  .old-line {
    display: flex;
    flex-wrap: wrap;

    .products {
      order: 1;
      width: 100%;
    }
  }
}
</style>
