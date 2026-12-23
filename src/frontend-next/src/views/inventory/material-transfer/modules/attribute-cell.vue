<script setup lang="ts">
import type { MaterialFieldDefinition } from '@/types/materialCatalog';
import { colorLabel, colorRows, fieldLabel, selectedColor, valuesFor } from '../transfer-row';
import type { TransferRow } from '../transfer-row';

/** 一项材料属性；面料颜色要连同色卡、色号一起选 */
const row = defineModel<TransferRow>('row', { required: true });
defineProps<{ field: MaterialFieldDefinition; shown: boolean; disabled: boolean }>();
const emit = defineEmits<{ chooseColor: [id: string]; change: [] }>();
</script>

<template>
  <span v-if="!shown">—</span>
  <span v-else-if="field.key === 'section_size' && !row.attributes.shape" class="text-secondary">请先选截面形状</span>
  <span v-else-if="!valuesFor(row, field.key).length" class="text-warning">
    {{ row.attributes[field.key] }}（待重选）
  </span>
  <ElSelect
    v-else-if="field.key === 'color' && row.category === 'fabric'"
    :model-value="selectedColor(row)?.id"
    :disabled="disabled"
    filterable
    clearable
    placeholder="色卡 / 色号 / 颜色"
    @update:model-value="emit('chooseColor', $event)"
  >
    <ElOption v-for="color in colorRows(row)" :key="color.id" :value="color.id" :label="colorLabel(color)" />
  </ElSelect>
  <ElSelect
    v-else
    v-model="row.attributes[field.key]"
    :disabled="disabled"
    filterable
    clearable
    :placeholder="fieldLabel(field)"
    @change="emit('change')"
  >
    <ElOption v-for="value in valuesFor(row, field.key)" :key="value" :value="value" :label="value" />
  </ElSelect>
</template>
