<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import type { BomLineInput } from '@/types/bom';
import { tubeSpecification } from '../../tube-specification';
import { injectBomEditor } from '../../use-bom-editor';
import CellError from './cell-error.vue';
import InputColumn from './input-column.vue';
import LineColumn from './line-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

/** 管材：只放每次都要看、要填的；余量看整单预览，备注、图片等在编辑窗口里填 */
const { tubeCalculations, tubeLoading, lineErrors } = injectBomEditor();

/** 留空时按切割长度自动算，算出的长度用浅色显示在格子里 */
function barLength(line: BomLineInput) {
  const length = compactDecimal(tubeCalculations(line).tube_cut_length_m);
  return length === '—' ? '自动' : length;
}

/** 正在重算时先显示省略号，免得看到旧数 */
const calculated = (line: BomLineInput, value: string | undefined) => (tubeLoading(line) ? '…' : compactDecimal(value));
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :min-width="58" />
  <TextColumn label="形状" :value="line => line.tube_shape" :min-width="62" />
  <TextColumn
    label="规格"
    :value="line => (line.tube_diameter || line.specification ? tubeSpecification(line) : '')"
    :min-width="94"
  />
  <TextColumn label="喷塑颜色" :value="line => line.tube_coating_color" :min-width="74" />
  <InputColumn label="切割长度（mm）" field="length_value" :width="112" />
  <InputColumn label="单耗" field="unit_consumption" :width="62" />
  <InputColumn label="切割支数" field="tube_cut_piece_count" :width="72" />
  <LineColumn label="总需求（支）" :min-width="92" align="right">
    <template #default="{ row }">
      <strong class="font-600">{{ tubeCalculations(row).total_consumption }}</strong>
    </template>
  </LineColumn>
  <InputColumn
    label="原材料长度（m）"
    field="source_raw_bar_length_m"
    title="留空自动计算，可手填至小数点后三位"
    :width="112"
    :placeholder="barLength"
  />
  <LineColumn label="采购根数" :min-width="70" align="right">
    <template #default="{ row }">
      <strong class="font-600">{{ tubeCalculations(row).base_purchase_bar_count }}</strong>
    </template>
  </LineColumn>
  <TextColumn
    label="单支重量（kg）"
    :value="line => calculated(line, line.purchase_unit_weight_kg)"
    :min-width="106"
    align="right"
  />
  <TextColumn
    label="喷塑面积（㎡）"
    :value="line => calculated(line, line.coating_unit_area_sqm)"
    :min-width="106"
    align="right"
  />
  <LineColumn label="建议采购重量（kg）" :min-width="132" align="right">
    <template #default="{ row }">
      <CellError v-if="lineErrors(row).dialog" :title="lineErrors(row).dialog" text="点“编辑”补填" />
      <template v-else>{{ calculated(row, tubeCalculations(row).suggested_purchase_weight_kg) }}</template>
    </template>
  </LineColumn>
</template>
