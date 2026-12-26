<script setup lang="ts">
import { computed } from 'vue';
import MaterialSelectionPanel from '@/components/products/MaterialSelectionPanel.vue';
import { bomCatalogCategories, fixedCategoryUnits } from '@/components/products/materialSelection';
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';

/** 在表格里选品名：同一个选择框里接着选材质、规格、颜色和单位 */
defineProps<{ line: BomLineInput }>();
const editor = injectBomEditor();
const { activeSection, canEdit, catalogRefreshKey, canAddCatalogName, canEditCatalogAttributes } = editor;

const title = computed(() => activeSection.value?.title ?? '');
const fixedUnit = computed(() => fixedCategoryUnits[bomCatalogCategories[title.value]]);
</script>

<template>
  <MaterialSelectionPanel
    presentation="dropdown"
    lazy
    :title="line.part_name"
    :section-title="title"
    :fixed-unit="fixedUnit"
    :show-label="false"
    :disabled="!canEdit"
    :line="line"
    :refresh-key="catalogRefreshKey"
    :can-add-catalog-name="canAddCatalogName"
    :can-edit-catalog-attributes="canEditCatalogAttributes"
    @loaded="editor.rememberTemplate"
    @catalog-attribute-added="editor.updateCatalogDraftVersions"
  />
</template>
