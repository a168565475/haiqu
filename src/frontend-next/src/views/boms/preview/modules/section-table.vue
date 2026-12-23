<script setup lang="ts">
import { computed } from 'vue';
import { bomPreviewCell, bomPreviewColumns } from '@/utils/bomPreview';
import { cuttingCalculation, legacyPipeCuttingValues } from '@/utils/bomCuttingQuantities';
import BomLineImageSummary from '@/components/BomLineImageSummary.vue';
import type { BomLine, BomSection } from '@/types/bom';

/** 一个用料分区的只读明细，列和取值由共用的 bomPreview 决定 */
const props = defineProps<{ section: BomSection; sections: BomSection[]; orderQuantity: string }>();

const columns = computed(() => bomPreviewColumns(props.section));
const tableWidth = computed(() => `${columns.value.reduce((sum, column) => sum + column.width, 0)}px`);

const numericKeys = new Set([
  'length_value',
  'unit_consumption',
  'total_consumption',
  'tube_cut_piece_count',
  'tube_cut_length_m',
  'branch_count',
  'suggested_purchase_weight_kg',
  'unit_material_weight_kg',
  'powder_coating_unit_area_sqm',
  'units_per_box',
  'order_cutting_sets',
  'order_cutting_pieces',
  'cutting_pieces_per_set',
  'cutting_sets_per_product',
  'parts_per_product',
  'pieces_per_part',
  'component_demand'
]);

function cuttingNote(line: BomLine) {
  if (line.component_kind || !/裁剪|裁片/.test(props.section.title)) return '';
  if (legacyPipeCuttingValues(line)) return '管材旧口径：片数和套数沿用编辑页只读展示，仍按原单位流转。';
  return cuttingCalculation(line, props.orderQuantity).error;
}

const cellText = (line: BomLine, key: string) =>
  bomPreviewCell(line, key, props.section, props.orderQuantity, props.sections);
</script>

<template>
  <div class="overflow-x-auto" tabindex="0" role="region" :aria-label="`${section.title}明细表格`">
    <table class="bom-table" :style="{ minWidth: tableWidth }">
      <colgroup>
        <col v-for="column in columns" :key="column.key" :style="{ width: `${column.width}px` }" />
      </colgroup>
      <thead>
        <tr>
          <th
            v-for="column in columns"
            :key="column.key"
            scope="col"
            :class="{ 'is-number': numericKeys.has(column.key) }"
          >
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(line, index) in section.lines" :key="line.id">
          <td
            v-for="column in columns"
            :key="column.key"
            :data-field="column.key"
            :class="{ 'is-number': numericKeys.has(column.key) }"
          >
            <template v-if="column.key === 'line_number'">{{ index + 1 }}</template>
            <BomLineImageSummary v-else-if="column.key === 'images'" :line="line" />
            <template v-else>
              {{ cellText(line, column.key) }}
              <small v-if="column.key === 'part_name' && line.material_catalog_archived" class="archived-catalog">
                档案已归档，请重新选档
              </small>
              <small v-if="column.key === 'part_name' && cuttingNote(line)">{{ cuttingNote(line) }}</small>
            </template>
          </td>
        </tr>
        <tr v-if="!section.lines.length">
          <td :colspan="columns.length" class="empty-row">暂无明细</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped lang="scss">
.bom-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;

  th,
  td {
    padding: 8px 12px;
    border-bottom: 1px solid var(--erp-color-border-subtle);
    overflow-wrap: anywhere;
    text-align: left;
    vertical-align: middle;
  }

  th {
    color: var(--erp-color-text-secondary);
    font-weight: 500;
    background: var(--erp-color-subtle);
  }

  th:first-child,
  td:first-child {
    padding-left: 16px;
  }

  tbody tr:last-child td {
    border-bottom: 0;
  }

  .is-number {
    text-align: right;
  }

  small {
    display: block;
    color: var(--erp-color-warning);
    font-size: 12px;
  }

  .empty-row {
    padding: 20px;
    color: var(--erp-color-text-secondary);
    text-align: center;
  }
}
</style>
