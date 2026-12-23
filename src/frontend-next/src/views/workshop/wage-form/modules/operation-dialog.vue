<script setup lang="ts">
import WorkshopConfigDialog from '@/components/workshop/WorkshopConfigDialog.vue';
import WorkshopConfigManager from '@/components/workshop/WorkshopConfigManager.vue';
import { injectWageForm } from '../use-wage-form';

/** 选用工价方案并维护工序，用生产配置的同一套界面 */
const {
  operationManagerVisible,
  isChange,
  isMetalWorkshop,
  form,
  selectedCraftId,
  operationProductNameOptions,
  selectOperationScheme,
  refreshOperationsAfterSave
} = injectWageForm();
</script>

<template>
  <WorkshopConfigDialog
    v-model="operationManagerVisible"
    class="wage-operation-dialog"
    :title="isChange ? '管理工序' : '工序信息管理'"
    :section-label="isChange ? undefined : '工价方案'"
    :fullscreen="!isChange"
  >
    <WorkshopConfigManager
      kind="operations"
      :initial-workshop="form.workshopId"
      :initial-craft="selectedCraftId"
      :initial-scheme-name="isChange ? undefined : form.operationProductName"
      :selectable-scheme-names="!isChange && !isMetalWorkshop ? operationProductNameOptions : undefined"
      @select-scheme="selectOperationScheme"
      @saved="refreshOperationsAfterSave()"
      @schemes-changed="refreshOperationsAfterSave(false)"
    />
  </WorkshopConfigDialog>
</template>
