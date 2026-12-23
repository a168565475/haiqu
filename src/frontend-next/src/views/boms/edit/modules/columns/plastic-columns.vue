<script setup lang="ts">
import { injectBomEditor } from '../../use-bom-editor';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const { formatHardwareColor } = injectBomEditor();
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :width="112" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.plastic_color || '')" :min-width="120" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="140" />
  <TextColumn label="单位" :value="line => line.unit" :width="64" />
  <InputColumn label="单个用量" field="unit_consumption" :width="112" />
  <InputColumn label="备注" field="notes" :min-width="150" :maxlength="500" />
  <ImageColumn />
</template>
