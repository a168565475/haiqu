<script setup lang="ts">
import { packagingQuantity } from '@/utils/bomPackagingQuantity';
import { injectBomEditor } from '../../use-bom-editor';
import InputColumn from './input-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const { bom, formatHardwareColor } = injectBomEditor();
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :min-width="96" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.packaging_color || '')" :min-width="110" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="140" />
  <TextColumn label="单位" :value="line => line.unit" :min-width="60" />
  <InputColumn label="用量（多少成品用一份）" field="units_per_box" :width="176" />
  <TextColumn
    label="需求数量"
    :value="line => packagingQuantity(line.units_per_box, bom?.order_quantity || '0')"
    :min-width="100"
    align="right"
  />
</template>
