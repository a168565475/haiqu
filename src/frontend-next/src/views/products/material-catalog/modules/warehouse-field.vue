<script setup lang="ts">
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';

defineProps<{ label: string; options: { value: string; label: string }[]; disabled: boolean }>();
const warehouseId = defineModel<string | null>({ required: true });
</script>

<template>
  <div class="flex-y-center gap-12px pb-8px">
    <span class="w-120px flex-none">{{ label }}</span>
    <MaterialCatalogSelect
      class="w-240px!"
      :model-value="warehouseId || ''"
      v-bind="{ ariaLabel: label }"
      :options="options"
      filterable
      clearable
      placeholder="选择现有仓库"
      :disabled="disabled"
      @update:model-value="warehouseId = $event || null"
    />
  </div>
</template>
