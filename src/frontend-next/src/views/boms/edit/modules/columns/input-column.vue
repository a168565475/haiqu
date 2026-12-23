<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';
import LineColumn from './line-column.vue';

/** 可直接在表格里填写的列 */
const props = withDefaults(
  defineProps<{
    label: string;
    field: 'unit_consumption' | 'units_per_box' | 'notes' | 'powder_coating_unit_area_sqm' | 'unit_material_weight_kg';
    width?: number;
    minWidth?: number;
    maxlength?: number;
    placeholder?: string;
  }>(),
  { width: undefined, minWidth: undefined, maxlength: undefined, placeholder: '填写' }
);
const emit = defineEmits<{ change: [line: BomLineInput] }>();
const { canEdit } = injectBomEditor();
/** 数字框默认较窄，这两列内容长一些 */
const inputWidth: Record<string, string> = { notes: 'max-w-200px', units_per_box: 'max-w-168px' };

function setValue(line: BomLineInput, value: string) {
  line[props.field] = value;
  emit('change', line);
}
</script>

<template>
  <LineColumn :label="label" :width="width" :min-width="minWidth">
    <template #default="{ row }">
      <ElInput
        :class="inputWidth[field] ?? 'max-w-112px'"
        :model-value="row[field]"
        :disabled="!canEdit"
        :aria-label="label"
        :maxlength="maxlength"
        :inputmode="field === 'notes' ? 'text' : 'decimal'"
        :placeholder="placeholder"
        @update:model-value="setValue(row, $event)"
      />
    </template>
  </LineColumn>
</template>
