<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrderPlace } from '@/types/finishedOverview';
import { summarizeZones } from '../use-finished-overview';

const props = defineProps<{ places: FinishedOverviewOrderPlace[]; columns: string[] }>();
const floors = computed(() =>
  summarizeZones(props.places)
    .map(floor => ({ ...floor, column: props.columns.indexOf(floor.zone) + 1 }))
    .sort((a, b) => (a.column || 3) - (b.column || 3))
);
</script>

<template>
  <span class="places" :class="{ 'is-empty': !floors.length }">
    <span v-for="floor in floors" :key="floor.zone" class="floor" :style="{ gridColumn: floor.column || 'auto' }">
      <span>{{ floor.zone }}</span>
      <b>{{ formatQuantity(floor.quantity) }}</b>
      <span v-if="floor.locations.length" class="location">
        <span v-if="floor.hasUnassigned">含</span>
        {{ floor.locations.length === 1 ? floor.locations[0] : `${formatQuantity(floor.locations.length)} 个库位` }}
      </span>
    </span>
    <span v-if="!floors.length" class="text-secondary">—</span>
  </span>
</template>

<style scoped lang="scss">
.places {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: center;
  gap: 4px clamp(16px, 2cqi, 32px);
  padding-left: var(--indent);
}

.floor {
  display: grid;
  max-width: 104px;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: baseline;
  column-gap: 4px;
  color: var(--erp-color-selected-text);

  b {
    font-size: 15px;
    font-weight: 600;
    text-align: right;
  }
}

.location {
  grid-column: 1 / -1;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;

  > span {
    margin-inline-end: 4px;
  }
}

@container (min-width: 801px) and (max-width: 1000px) {
  .places {
    grid-row: 1 / 3;
    grid-column: 5;

    &.is-empty {
      grid-row: 1;
    }
  }
}

@container (max-width: 800px) {
  .places {
    grid-column: 1 / -1;
    max-width: 288px;
    padding: 4px 0 0 20px;
  }
}
</style>
