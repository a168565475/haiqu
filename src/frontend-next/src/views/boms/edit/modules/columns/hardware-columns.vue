<script setup lang="ts">
import { computed } from 'vue';
import { setManualHardwareWeight } from '../../../useHardwareWeightPreview';
import { injectBomEditor } from '../../use-bom-editor';
import { useHardwareSpray } from '../../use-hardware-spray';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';
import LineColumn from './line-column.vue';

const { activeSection, canEdit, catalogRefreshKey, formatHardwareColor, tubeCoatingColors, tubeOptionsLoading } =
  injectBomEditor();
const { sprayState, sprayError, loadSpray } = useHardwareSpray(
  computed(() => activeSection.value?.lines ?? []),
  catalogRefreshKey
);
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :width="96" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.hardware_color || '')" :min-width="110" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="130" />
  <TextColumn label="单位" :value="line => line.unit" :width="64" />
  <InputColumn label="单个用量" field="unit_consumption" :width="100" />
  <InputColumn
    label="单个材料重量（kg）"
    field="unit_material_weight_kg"
    :width="152"
    @change="setManualHardwareWeight"
  />
  <LineColumn label="喷塑颜色" :min-width="150">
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
        <ElOption v-for="item in tubeCoatingColors" :key="item.id" :label="item.color_name" :value="item.color_name" />
      </ElSelect>
      <span v-else-if="sprayState(row) === 'error'" role="alert" :title="sprayError(row)">
        配置读取失败
        <ElButton link type="primary" @click="loadSpray">重试</ElButton>
      </span>
      <span v-else-if="sprayState(row) === 'loading'" class="text-secondary">读取配置中…</span>
      <template v-else>{{ row.powder_coating_color || '—' }}</template>
    </template>
  </LineColumn>
  <InputColumn label="喷塑单个面积（㎡）" field="powder_coating_unit_area_sqm" :width="152" />
  <InputColumn label="备注" field="notes" :min-width="150" :maxlength="500" />
  <ImageColumn />
</template>
