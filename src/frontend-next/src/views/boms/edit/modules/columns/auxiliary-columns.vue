<script setup lang="ts">
import { injectBomEditor } from '../../use-bom-editor';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import LegacySelectColumn from './legacy-select-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const editor = injectBomEditor();
const { auxiliaryLineHasActiveProduct } = editor;
</script>

<template>
  <NameColumn />
  <LegacySelectColumn
    label="规格"
    field="source_accessory_specification_id"
    :min-width="140"
    :text="line => line.specification"
    :options="editor.auxiliarySpecificationOptions"
    :selectable="auxiliaryLineHasActiveProduct"
    @select="editor.setAuxiliarySpecification"
  />
  <LegacySelectColumn
    label="颜色"
    field="source_accessory_color_id"
    :min-width="130"
    :text="line => line.accessory_color"
    :options="editor.auxiliaryColorOptions"
    :selectable="auxiliaryLineHasActiveProduct"
    @select="editor.setAuxiliaryColor"
  />
  <LegacySelectColumn
    label="材质"
    field="source_accessory_material_id"
    :min-width="120"
    :text="line => line.material"
    :options="editor.auxiliaryMaterialOptions"
    :selectable="auxiliaryLineHasActiveProduct"
    @select="editor.setAuxiliaryMaterial"
  />
  <TextColumn label="单位" :value="line => line.unit || '待维护'" :width="72" />
  <InputColumn label="单个用量" field="unit_consumption" :width="112" />
  <InputColumn label="备注" field="notes" :min-width="150" :maxlength="500" />
  <ImageColumn />
</template>
