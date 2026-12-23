<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';
import LineColumn from './line-column.vue';

type LegacySource =
  | 'source_accessory_specification_id'
  | 'source_accessory_color_id'
  | 'source_accessory_material_id'
  | 'source_fabric_specification_id'
  | 'source_fabric_material_id'
  | 'source_product_color_id'
  | 'source_fabric_width_id';

/** 没有关联材料档案的旧明细在这里选生产维护选项；已选档的只显示文字 */
defineProps<{
  label: string;
  field: LegacySource;
  text: (line: BomLineInput) => string;
  options: (line: BomLineInput) => Array<{ id: string; label: string; disabled?: boolean }>;
  selectable: (line: BomLineInput) => boolean;
  clearable?: boolean;
  minWidth?: number;
}>();
const emit = defineEmits<{ select: [line: BomLineInput, value: string | null] }>();
const { canEdit } = injectBomEditor();
</script>

<template>
  <LineColumn :label="label" :min-width="minWidth" show-overflow-tooltip>
    <template #default="{ row }">
      <ElSelect
        v-if="selectable(row)"
        :model-value="row[field]"
        filterable
        :clearable="clearable"
        :value-on-clear="null"
        :disabled="!canEdit"
        :aria-label="label"
        :placeholder="text(row) || `选择${label}`"
        @change="emit('select', row, $event)"
      >
        <ElOption
          v-for="item in options(row)"
          :key="item.id"
          :label="item.label"
          :value="item.id"
          :disabled="item.disabled"
        />
      </ElSelect>
      <template v-else>{{ text(row) || '—' }}</template>
    </template>
  </LineColumn>
</template>
