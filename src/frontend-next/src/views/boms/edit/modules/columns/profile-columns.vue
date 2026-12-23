<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';
import LineColumn from './line-column.vue';

const { tubeCalculations } = injectBomEditor();

function tubeSpecification(line: BomLineInput) {
  if (line.tube_diameter && line.tube_thickness) return `${line.tube_diameter}*${line.tube_thickness}`;
  return line.specification || `${line.tube_diameter || '—'} × ${line.tube_thickness || '—'}`;
}
</script>

<template>
  <NameColumn label="部件名称" :min-width="140" />
  <TextColumn label="材质" :value="line => line.material" :width="88" />
  <TextColumn label="规格" :value="tubeSpecification" :min-width="120" />
  <TextColumn label="喷塑颜色" :value="line => line.tube_coating_color" :min-width="100" />
  <TextColumn label="切割长度（mm）" :value="line => compactDecimal(line.length_value)" :width="124" align="right" />
  <TextColumn label="单耗" :value="line => compactDecimal(line.unit_consumption)" :width="72" align="right" />
  <TextColumn label="切割支数" :value="line => line.tube_cut_piece_count" :width="88" align="right" />
  <LineColumn label="总需求（支）" :width="112" align="right">
    <template #default="{ row }">
      <strong class="font-600">{{ tubeCalculations(row).total_consumption }}</strong>
    </template>
  </LineColumn>
  <TextColumn
    label="原材料长度（m）"
    :value="line => compactDecimal(tubeCalculations(line).tube_cut_length_m)"
    :width="128"
    align="right"
  />
  <LineColumn label="采购根数" :width="88" align="right">
    <template #default="{ row }">
      <strong class="font-600">{{ tubeCalculations(row).base_purchase_bar_count }}</strong>
    </template>
  </LineColumn>
  <TextColumn
    label="采购余量（根）"
    :value="line => tubeCalculations(line).purchase_allowance_bar_count"
    :width="120"
    align="right"
  />
  <TextColumn
    label="建议采购重量（kg）"
    :value="line => compactDecimal(tubeCalculations(line).suggested_purchase_weight_kg)"
    :width="144"
    align="right"
  />
  <TextColumn label="备注" :value="line => line.notes" :min-width="110" />
</template>
