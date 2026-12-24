<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import type { LineField } from '../../use-line-errors';
import { injectBomEditor } from '../../use-bom-editor';
import CellError from './cell-error.vue';
import LineColumn from './line-column.vue';

type InputField = Extract<
  LineField,
  | 'length_value'
  | 'unit_consumption'
  | 'tube_cut_piece_count'
  | 'source_raw_bar_length_m'
  | 'units_per_box'
  | 'unit_material_weight_kg'
>;

/** 可直接在表格里填写的数字列，离开格子时检查 */
const props = withDefaults(
  defineProps<{
    label: string;
    field: InputField;
    width: number;
    title?: string;
    placeholder?: string | ((line: BomLineInput) => string);
    /** 除填写检查外的提示，例如公式算不出来 */
    problem?: (line: BomLineInput) => string;
  }>(),
  { title: undefined, placeholder: '填写', problem: undefined }
);
const emit = defineEmits<{ change: [line: BomLineInput] }>();
const { canEdit, lineErrors, touchLine } = injectBomEditor();

const errorOf = (line: BomLineInput) => lineErrors(line)[props.field] || props.problem?.(line);
const placeholderOf = (line: BomLineInput) =>
  typeof props.placeholder === 'function' ? props.placeholder(line) : props.placeholder;

function setValue(line: BomLineInput, value: string) {
  line[props.field] = value;
  emit('change', line);
}

function finish(line: BomLineInput) {
  const text = String(line[props.field] ?? '').trim();
  if (text !== (line[props.field] ?? '')) line[props.field] = text;
  touchLine(line, props.field);
}
</script>

<template>
  <LineColumn :label="label" :width="width" align="right">
    <template #default="{ row }">
      <ElInput
        :model-value="row[field]"
        :disabled="!canEdit"
        :aria-label="label"
        :aria-invalid="Boolean(errorOf(row))"
        :class="{ 'is-invalid': errorOf(row) }"
        :title="title"
        inputmode="decimal"
        :placeholder="placeholderOf(row)"
        @update:model-value="setValue(row, $event)"
        @blur="finish(row)"
      />
      <CellError :text="errorOf(row)" />
    </template>
  </LineColumn>
</template>
