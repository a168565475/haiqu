<script setup lang="ts">
import { useTemplateRef, watch } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import OperationSchemes from '../../operation-schemes/index.vue';
import SchemeEditor from '../../operation-schemes/scheme-editor.vue';
import { injectWageForm } from '../use-wage-form';

/** 选用工价方案的窗口，和直接编辑当前方案的窗口；存完都留在新建工价这一页 */
const {
  operationManagerVisible,
  editRequest,
  editingScheme,
  isChange,
  isMetalWorkshop,
  form,
  selectedCraftId,
  selectedCraft,
  scheduleProduct,
  selectOperationScheme,
  refreshOperations
} = injectWageForm();

const editor = useTemplateRef<InstanceType<typeof SchemeEditor>>('editor');
watch(editRequest, () =>
  editor.value?.open({
    craftId: selectedCraftId.value,
    craftName: selectedCraft.value?.name ?? '',
    ...(isMetalWorkshop.value ? { tube: true } : { name: form.operationProductName })
  })
);
</script>

<template>
  <AppWindowDialog
    v-model="operationManagerVisible"
    class="wage-operation-dialog"
    :title="isMetalWorkshop ? '管材工序' : '选择或新建方案'"
    :width="1080"
    :height="680"
    destroy-on-close
  >
    <OperationSchemes
      :craft-id="selectedCraftId"
      :selected="form.operationProductName"
      :selectable="!isChange && !isMetalWorkshop"
      :product-name="scheduleProduct?.product_name"
      @select="selectOperationScheme"
      @changed="refreshOperations"
      @editing="editingScheme = $event"
    />
  </AppWindowDialog>
  <SchemeEditor ref="editor" @saved="refreshOperations" @editing="editingScheme = $event" />
</template>
