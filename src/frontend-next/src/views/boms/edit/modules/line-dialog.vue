<script setup lang="ts">
import { computed } from 'vue';
import { useImagePaste } from '@/composables/useImagePaste';
import BomLineEditorDialog from '@/components/BomLineEditorDialog.vue';
import BomLineEditorForm from '../../BomLineEditorForm.vue';
import { number } from '../../bomEditorHelpers';
import { injectBomEditor } from '../use-bom-editor';

/** 单行编辑窗口：表单沿用共用组件，底部三个按钮 */
const editor = injectBomEditor();
const { lineDrawerVisible, lineDrawerTitle, editingCatalogMode, editingFabricSourceKey, drawerNextActionLabel } =
  editor;
const { imagesBusy, saving, calculatingLine, advancingLineDrawer } = editor;

// 不用先打开图片窗口，在编辑窗口里也能直接粘贴
useImagePaste(
  () => lineDrawerVisible.value && !editor.imageManagerVisible.value && !imagesBusy.value && editor.canEdit.value,
  editor.uploadLineImages
);

const formProps = computed(() => ({
  catalogMode: editingCatalogMode.value,
  canAddCatalogName: editor.canAddCatalogName.value,
  canEditCatalogAttributes: editor.canEditCatalogAttributes.value,
  catalogRefreshKey: editor.catalogRefreshKey.value,
  componentUnits: editor.editorReferenceOptions.value?.component_units || [],
  changeComponentType: editor.requestComponentType,
  editingSection: editor.editingSection.value,
  editingLineDraft: editor.editingLineDraft.value,
  editorReferenceOptionsError: editor.editorReferenceOptionsError.value,
  ensureEditorReferenceOptions: editor.ensureEditorReferenceOptions,
  tubeCoatingColors: editor.tubeCoatingColors.value,
  tubeOptionsLoading: editor.tubeOptionsLoading.value,
  editingLineCalculations: editor.editingLineCalculations.value,
  tubeCalculationLoading: editor.tubeFormulaPreview.loading.value,
  tubeCalculationReadonly: editor.tubeFormulaPreview.readonly.value,
  hardwareWeightLoading: editor.hardwareWeightPreview.loading.value,
  hardwareWeightError: editor.hardwareWeightPreview.error.value,
  hardwareWeightNotice: editor.hardwareWeightPreview.manualNotice.value,
  normalizeTubeCutPieceCount: editor.normalizeTubeCutPieceCount,
  displayLineImages: editor.displayLineImages,
  openLineImageManager: editor.openLineImageManager,
  formatHardwareColor: editor.formatHardwareColor,
  auxiliaryLineHasActiveProduct: editor.auxiliaryLineHasActiveProduct,
  auxiliarySpecificationOptions: editor.auxiliarySpecificationOptions,
  setAuxiliarySpecification: editor.setAuxiliarySpecification,
  auxiliaryColorOptions: editor.auxiliaryColorOptions,
  setAuxiliaryColor: editor.setAuxiliaryColor,
  auxiliaryMaterialOptions: editor.auxiliaryMaterialOptions,
  setAuxiliaryMaterial: editor.setAuxiliaryMaterial,
  fabricSpecificationOptions: editor.fabricSpecificationOptions,
  setFabricSpecification: editor.setFabricSpecification,
  fabricColorSnapshot: editor.fabricColorSnapshot,
  fabricColorOptions: editor.fabricColorOptions,
  setFabricColor: editor.setFabricColor,
  fabricMaterialOptions: editor.fabricMaterialOptions,
  setFabricMaterial: editor.setFabricMaterial,
  fabricWidthOptions: editor.fabricWidthOptions,
  setFabricWidth: editor.setFabricWidth,
  isPipeCuttingLine: editor.isPipeCuttingLine,
  fabricSourceLines: editor.editingSourceLines.value,
  sourceOptions: editor.editingSourceOptions.value,
  legacyPipeCuttingValues: editor.legacyPipeCuttingValues,
  editingCuttingCalculation: editor.editingCuttingCalculation.value,
  bom: editor.bom.value,
  number
}));
</script>

<template>
  <BomLineEditorDialog
    v-model="lineDrawerVisible"
    :title="lineDrawerTitle"
    :before-close="editor.beforeLineDrawerClose"
    @closed="editor.resetLineDrawer"
  >
    <BomLineEditorForm
      v-bind="formProps"
      v-model:editing-fabric-source-key="editingFabricSourceKey"
      @use-catalog="editingCatalogMode = true"
      @catalog-attribute-added="editor.updateCatalogDraftVersions"
    />
    <template #footer>
      <div class="flex justify-end gap-8px">
        <ElButton :disabled="imagesBusy" @click="editor.cancelLineDrawer">取消</ElButton>
        <ElButton :loading="calculatingLine" :disabled="saving || imagesBusy" @click="editor.applyLineDrawer">
          应用修改
        </ElButton>
        <ElButton
          type="primary"
          :disabled="saving || calculatingLine || advancingLineDrawer || imagesBusy"
          @click="editor.saveAndEditNextLine"
        >
          {{ drawerNextActionLabel }}
        </ElButton>
      </div>
    </template>
  </BomLineEditorDialog>
</template>
