<script setup lang="ts">
import type { Placement } from '../use-placement';

defineProps<{ placement: Placement; disabled: boolean; batch: boolean }>();
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-24px gap-y-8px" data-testid="placement">
    <label class="flex-y-center gap-8px">
      <span>{{ batch ? '统一设置半成品仓' : '半成品仓' }}</span>
      <ElSelect
        class="w-180px!"
        :model-value="placement.warehouseId.value"
        aria-label="半成品仓"
        :disabled="disabled || !placement.warehouseOptions.value.length"
        :placeholder="placement.warehouseOptions.value.length ? '请选择半成品仓' : '暂无可用半成品仓'"
        @change="placement.applyPlace($event, '')"
      >
        <ElOption v-for="[id, name] in placement.warehouseOptions.value" :key="id" :label="name" :value="id" />
      </ElSelect>
    </label>
    <label class="flex-y-center gap-8px">
      <span>库区</span>
      <ElSelect
        class="w-180px!"
        :model-value="placement.zoneId.value"
        aria-label="库区"
        :disabled="disabled || !placement.warehouseId.value"
        :placeholder="placement.differentSewingZones.value ? '原库区不同，请统一选择' : '请选择库区'"
        @change="placement.applyPlace(placement.warehouseId.value, $event)"
      >
        <ElOption v-for="zone in placement.zoneOptions.value" :key="zone.id" :label="zone.name" :value="zone.id" />
      </ElSelect>
    </label>
  </div>
</template>
