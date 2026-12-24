<script setup lang="ts">
import { injectBomEditor } from '../../use-bom-editor';
import InputColumn from './input-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const { formatHardwareColor } = injectBomEditor();
</script>

<template>
  <NameColumn />
  <TextColumn label="材质" :value="line => line.material" :min-width="96" />
  <TextColumn label="颜色" :value="line => formatHardwareColor(line.plastic_color || '')" :min-width="100" />
  <TextColumn label="规格" :value="line => line.specification" :min-width="150" />
  <TextColumn label="单位" :value="line => line.unit" :min-width="60" />
  <InputColumn label="单个用量" field="unit_consumption" :width="110" />
</template>
