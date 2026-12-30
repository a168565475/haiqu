<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewStock } from '@/types/finishedOverview';
import type { PeriodTile } from '../use-finished-overview';

defineProps<{ period: PeriodTile; stock: FinishedOverviewStock }>();
</script>

<template>
  <header class="summary" aria-live="polite">
    <template v-if="period.orders">
      <div>
        <h2>
          {{ period.label }}{{ period.key === 'late' || period.key === 'undated' ? '还要出' : '要出' }}
          <b>{{ formatQuantity(period.need) }}</b>
          件
        </h2>
        <p class="order-counts">
          <span>货够了 {{ formatQuantity(period.orders - period.shortOrders) }} 张</span>
          <span>还差货 {{ formatQuantity(period.shortOrders) }} 张</span>
        </p>
      </div>
      <div class="balance">
        <div class="amounts">
          <span>
            在库能出
            <b>{{ formatQuantity(period.ready) }}</b>
          </span>
          <span :class="{ 'has-shortage': period.short > 0 }">
            还差
            <b>{{ formatQuantity(period.short) }}</b>
          </span>
        </div>
        <div class="split" aria-hidden="true">
          <i :style="{ flexGrow: period.ready }"></i>
          <i :style="{ flexGrow: period.short }"></i>
        </div>
      </div>
    </template>
    <h2 v-else>{{ period.label }}没有要出的货</h2>
    <div v-if="stock.total" class="warehouse">
      <p>
        在库
        <b>{{ formatQuantity(stock.total) }}</b>
        件
      </p>
      <p>
        <b>{{ formatQuantity(stock.old) }}</b>
        件放了 90 天以上
      </p>
    </div>
    <p v-else class="warehouse">现在没有在库成品</p>
  </header>
</template>

<style scoped lang="scss">
.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px clamp(20px, 3cqi, 56px);
  padding: 14px var(--gutter);
  border: 1px solid var(--erp-color-border);
  border-bottom: 0;
  border-radius: var(--erp-radius-surface) var(--erp-radius-surface) 0 0;
  background: var(--erp-color-surface);
}

h2,
.amounts,
.amounts span {
  display: flex;
  align-items: baseline;
  gap: 6px;
  white-space: nowrap;
}

h2 {
  flex-wrap: wrap;
  font-size: 17px;
  font-weight: 600;

  b {
    margin-left: 4px;
    font-size: clamp(28px, 2.7cqi, 38px);
    line-height: 44px;
  }
}

b {
  font-weight: 600;
}

.order-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
  color: var(--erp-color-text-secondary);
}

.balance {
  flex: 1 1 264px;
  max-width: 580px;
}

.amounts {
  flex-wrap: wrap;
  justify-content: space-between;

  span:first-child {
    color: var(--erp-color-selected-text);
  }

  b {
    font-size: clamp(17px, 1.55cqi, 22px);
    line-height: 28px;
  }
}

.has-shortage {
  color: var(--erp-color-warning);
}

.split {
  display: flex;
  height: 7px;
  overflow: hidden;
  margin-top: 6px;
  border-radius: 4px;

  i:first-child {
    background: var(--erp-color-brand);
  }

  i:last-child {
    background: var(--erp-color-warning-border);
  }
}

.warehouse {
  margin-left: auto;
  color: var(--erp-color-text-secondary);
  font-size: 14px;
  text-align: right;
  line-height: 24px;

  b {
    color: var(--erp-color-text-primary);
    font-size: 17px;
  }
}
</style>
