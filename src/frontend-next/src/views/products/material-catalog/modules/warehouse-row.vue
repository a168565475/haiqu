<script setup lang="ts">
import { computed } from 'vue';
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';
import type { MaterialPlace } from '@/types/materialCatalog';

/** 原料放在哪个仓、几楼，和半成品仓库放在同一行 */
const { options, places } = defineProps<{
  hasBase: boolean;
  hasSemi: boolean;
  options: { value: string; label: string }[];
  places: MaterialPlace[];
  disabled: boolean;
}>();
const base = defineModel<string | null>('base', { required: true });
const zone = defineModel<string | null>('zone');
const semi = defineModel<string | null>('semi', { required: true });

/** 只设了仓库、这个仓又只有一个库区的，就是它 */
const chosen = computed(() => {
  if (zone.value) return places.find(item => item.id === zone.value);
  const inWarehouse = places.filter(item => item.warehouse_id === base.value);
  return inWarehouse.length === 1 ? inWarehouse[0] : undefined;
});
/** 仓库设了、几楼没说清的，照实显示，等人来选 */
const unsettled = computed(() => {
  if (!base.value || chosen.value) return '';
  const name = options.find(item => item.value === base.value)?.label ?? '原来的仓库';
  return zone.value ? `${name}（库区已停用）` : `${name}（没选几楼）`;
});
const placeOptions = computed(() => [
  ...(unsettled.value ? [{ value: base.value!, label: unsettled.value }] : []),
  ...places.map(item => ({ value: item.id, label: item.label }))
]);

function choosePlace(value: string) {
  if (value && value === base.value) return;
  const place = places.find(item => item.id === value);
  zone.value = place?.id ?? null;
  base.value = place?.warehouse_id ?? null;
}
</script>

<template>
  <div class="flex-y-center flex-wrap gap-x-24px gap-y-8px pb-8px">
    <div v-if="hasBase" class="flex-y-center gap-12px">
      <span class="w-120px flex-none">原料放在</span>
      <MaterialCatalogSelect
        class="w-200px!"
        :model-value="chosen?.id || (unsettled ? base! : '')"
        v-bind="{ ariaLabel: '原料放在' }"
        :options="placeOptions"
        filterable
        clearable
        placeholder="选择仓库和楼层"
        :disabled="disabled"
        @update:model-value="choosePlace($event || '')"
      />
    </div>
    <div v-if="hasSemi" class="flex-y-center gap-12px">
      <span class="flex-none" :class="{ 'w-120px': !hasBase }">半成品仓库</span>
      <MaterialCatalogSelect
        class="w-200px!"
        :model-value="semi || ''"
        v-bind="{ ariaLabel: '半成品仓库' }"
        :options="options"
        filterable
        clearable
        placeholder="选择现有仓库"
        :disabled="disabled"
        @update:model-value="semi = $event || null"
      />
    </div>
  </div>
</template>
