<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';
import InputColumn from './input-column.vue';
import LegacySelectColumn from './legacy-select-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';

const editor = injectBomEditor();
/** 没有关联档案的旧面料仍按旧的公共选项选；新行先选品名 */
const isLegacy = (line: BomLineInput) => Boolean(line.id && !line.never_finished && !line.material_catalog_id);
</script>

<template>
  <NameColumn>
    <template #legacy="{ row }">
      <ElInput
        v-model="row.part_name"
        class="min-w-0 flex-1"
        aria-label="裁片"
        maxlength="300"
        placeholder="填写裁片"
      />
    </template>
  </NameColumn>
  <LegacySelectColumn
    label="规格"
    field="source_fabric_specification_id"
    clearable
    :min-width="130"
    :text="line => line.specification"
    :options="editor.fabricSpecificationOptions"
    :selectable="isLegacy"
    @select="editor.setFabricSpecification"
  />
  <LegacySelectColumn
    label="材质"
    field="source_fabric_material_id"
    clearable
    :min-width="120"
    :text="line => line.material"
    :options="editor.fabricMaterialOptions"
    :selectable="isLegacy"
    @select="editor.setFabricMaterial"
  />
  <LegacySelectColumn
    label="色卡"
    field="source_product_color_id"
    clearable
    :min-width="130"
    :text="editor.fabricColorSnapshot"
    :options="editor.fabricColorOptions"
    :selectable="isLegacy"
    @select="editor.setFabricColor"
  />
  <TextColumn label="颜色" :value="line => line.fabric_color_name" :min-width="96" />
  <TextColumn label="色号" :value="line => line.fabric_color_code" :min-width="96" />
  <LegacySelectColumn
    label="门幅"
    field="source_fabric_width_id"
    clearable
    :min-width="100"
    :text="line => line.fabric_width"
    :options="editor.fabricWidthOptions"
    :selectable="isLegacy"
    @select="editor.setFabricWidth"
  />
  <InputColumn label="单耗" field="unit_consumption" :width="96" />
  <TextColumn label="单位" :value="line => line.unit || '米'" :min-width="56" />
</template>
