<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewShippedMonth } from '@/types/finishedOverview';

const props = defineProps<{ months: FinishedOverviewShippedMonth[] }>();
const peak = computed(() => Math.max(1, ...props.months.map(row => row.quantity)));
</script>

<template>
  <figure aria-label="近十二个月每月出库数量">
    <figcaption>近 12 个月</figcaption>
    <ol>
      <li v-for="row in months" :key="row.month">
        <div class="volume">
          <b>{{ formatQuantity(row.quantity) }}</b>
          <i :style="{ height: `${(row.quantity / peak) * 76}px` }" aria-hidden="true"></i>
        </div>
        <time :datetime="row.month">{{ row.month }}</time>
      </li>
    </ol>
  </figure>
</template>

<style scoped lang="scss">
figure {
  margin: 16px 0 4px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--erp-color-border);
}

figcaption {
  color: var(--erp-color-text-secondary);
}

ol {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  row-gap: 12px;
  text-align: center;
}

.volume {
  display: flex;
  height: 104px;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  border-bottom: 1px solid var(--erp-color-border-strong);

  b {
    font-weight: 500;
  }

  i {
    width: min(45%, 48px);
    border-radius: 3px 3px 0 0;
    background: var(--erp-color-brand);
  }
}

time {
  display: block;
  margin-top: 4px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}

@container (max-width: 820px) {
  ol {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
}

@container (max-width: 430px) {
  ol {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
