<script setup lang="ts">
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';

/** 原料仓库和半成品仓库放在同一行 */
defineProps<{
  hasBase: boolean;
  hasSemi: boolean;
  options: { value: string; label: string }[];
  disabled: boolean;
}>();
const base = defineModel<string | null>('base', { required: true });
const semi = defineModel<string | null>('semi', { required: true });
</script>

<template>
  <div class="flex-y-center flex-wrap gap-x-24px gap-y-8px pb-8px">
    <div v-if="hasBase" class="flex-y-center gap-12px">
      <span class="w-120px flex-none">原料仓库</span>
      <MaterialCatalogSelect
        class="w-200px!"
        :model-value="base || ''"
        v-bind="{ ariaLabel: '原料仓库' }"
        :options="options"
        filterable
        clearable
        placeholder="选择现有仓库"
        :disabled="disabled"
        @update:model-value="base = $event || null"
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
