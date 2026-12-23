<script setup lang="ts">
import { packagingQuantity } from '@/utils/bomPackagingQuantity';
import { injectBomEditor } from '../../use-bom-editor';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const { bom, formatHardwareColor } = injectBomEditor();
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :width="104" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.packaging_color || '')" :min-width="110" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="140" />
  <TextColumn label="单位" :value="line => line.unit" :width="64" />
  <InputColumn label="用量（多少成品用一份）" field="units_per_box" :width="184" placeholder="正数，最多 4 位小数" />
  <TextColumn
    label="需求数量"
    :value="line => packagingQuantity(line.units_per_box, bom?.order_quantity || '0')"
    :width="112"
    align="right"
  />
  <ImageColumn />
</template>
