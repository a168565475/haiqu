<script setup lang="ts">
import type { BomLineInput } from '@/types/bom';
import BomMaterialName from '../../../BomMaterialName.vue';
import { injectBomEditor } from '../../use-bom-editor';
import ImageColumn from './image-column.vue';
import InputColumn from './input-column.vue';
import LegacySelectColumn from './legacy-select-column.vue';
import NameColumn from './name-column.vue';
import TextColumn from './text-column.vue';
import LineColumn from './line-column.vue';

const editor = injectBomEditor();
const { activeSection, canEdit, aiCreatedByLine, pendingCatalogIds, canReviewCatalog } = editor;
const isLegacy = (line: BomLineInput) => !line.material_catalog_id;
/** 旧面料的裁片名称可以直接改；全部已选档时只显示名称 */
const hasLegacyLines = () => activeSection.value?.lines.some(isLegacy);
const isPending = (line: BomLineInput) => canReviewCatalog.value && pendingCatalogIds.value.has(line.id || '');
</script>

<template>
  <LineColumn v-if="hasLegacyLines()" label="裁片" :min-width="200" fixed="left">
    <template #default="{ row }">
      <div class="flex-y-center gap-6px">
        <ElInput
          v-if="isLegacy(row)"
          v-model="row.part_name"
          class="min-w-0 flex-1"
          :disabled="!canEdit"
          aria-label="裁片"
          maxlength="300"
          placeholder="填写裁片"
        />
        <BomMaterialName
          :name="isLegacy(row) ? undefined : row.part_name || '—'"
          :pending="isPending(row)"
          :ai-created="aiCreatedByLine.get(row.id || '')"
        />
      </div>
    </template>
  </LineColumn>
  <NameColumn v-else label="裁片" />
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
    :min-width="170"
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
  <InputColumn label="单耗" field="unit_consumption" :width="104" />
  <TextColumn label="单位" :value="line => line.unit || '米'" :width="60" />
  <InputColumn label="备注" field="notes" :min-width="150" :maxlength="500" />
  <ImageColumn />
</template>
