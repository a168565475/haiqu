<script setup lang="ts">
import { computed } from 'vue';
import MaterialSelectionPanel from '@/components/products/MaterialSelectionPanel.vue';
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../../use-bom-editor';

/** 在表格里选品名：同一个选择框里接着选材质、规格、颜色和单位 */
defineProps<{ line: BomLineInput }>();
const editor = injectBomEditor();
const { activeSection, canEdit, catalogRefreshKey, canAddCatalogName, canEditCatalogAttributes } = editor;

const title = computed(() => activeSection.value?.title ?? '');
const fixedUnits: Record<string, '根' | '米'> = { 管材类: '根', 面料类: '米' };
</script>

<template>
  <MaterialSelectionPanel
    presentation="dropdown"
    lazy
    :title="line.part_name"
    :section-title="title"
    :fixed-unit="fixedUnits[title]"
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
