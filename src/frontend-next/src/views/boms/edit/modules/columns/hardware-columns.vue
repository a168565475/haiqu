<script setup lang="ts">
import { computed } from 'vue';
import type { BomLineInput } from '@/types/bom';
import { setManualHardwareWeight } from '../../../useHardwareWeightPreview';
import { injectBomEditor } from '../../use-bom-editor';
import { useHardwareSpray } from '../../use-hardware-spray';
import InputColumn from './input-column.vue';
import LineColumn from './line-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

/** 五金：喷塑面积、重量计算方式、备注和图片很少填，在编辑窗口里 */
const editor = injectBomEditor();
const { activeSection, canEdit, catalogRefreshKey, formatHardwareColor, tubeCoatingColors, tubeOptionsLoading } =
  editor;
const { hardwareLoading, hardwareWeightProblem, hardwareWeightReminder } = editor;
const { sprayState, sprayColors, sprayError, loadSpray } = useHardwareSpray(
  computed(() => activeSection.value?.lines ?? []),
  catalogRefreshKey
);

/** 没有关联档案的旧明细用生产维护里的颜色 */
const colorOptions = (line: BomLineInput) =>
  line.material_catalog_id ? sprayColors(line) : tubeCoatingColors.value.map(item => item.color_name);
const weightPlaceholder = (line: BomLineInput) => (hardwareLoading(line) ? '计算中…' : '填写');
const weightProblem = (line: BomLineInput) =>
  hardwareWeightProblem(line) ? '算不出，请直接填' : hardwareWeightReminder(line) && '规格变了，请核对';
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :min-width="80" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.hardware_color || '')" :min-width="90" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="130" />
  <TextColumn label="单位" :value="line => line.unit" :min-width="56" />
  <InputColumn label="单个用量" field="unit_consumption" :width="92" />
  <InputColumn
    label="单个材料重量（kg）"
    field="unit_material_weight_kg"
    :width="140"
    :placeholder="weightPlaceholder"
    :problem="weightProblem"
    @change="setManualHardwareWeight"
  />
  <LineColumn label="喷塑颜色" :width="150">
    <template #default="{ row }">
      <span v-if="sprayState(row) === 'archived'" class="text-warning">档案已归档，请重新选档</span>
      <ElSelect
        v-else-if="sprayState(row) === 'on'"
        v-model="row.powder_coating_color"
        filterable
        clearable
        value-on-clear=""
        aria-label="喷塑颜色"
        :loading="tubeOptionsLoading"
        :disabled="!canEdit"
        placeholder="选择颜色"
      >
        <ElOption v-for="color in colorOptions(row)" :key="color" :label="color" :value="color" />
      </ElSelect>
      <span v-else-if="sprayState(row) === 'error'" role="alert" :title="sprayError(row)">
        配置读取失败
        <ElButton link type="primary" @click="loadSpray">重试</ElButton>
      </span>
      <span v-else-if="sprayState(row) === 'loading'" class="text-secondary">读取配置中…</span>
      <template v-else>{{ row.powder_coating_color || '—' }}</template>
    </template>
  </LineColumn>
</template>
