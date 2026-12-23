<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import RawMaterialManagementView from '@/views/products/RawMaterialManagementView.vue';
import { injectBomEditor } from '../use-bom-editor';

/** 「维护配置」窗口：直接打开当前品名，保存后刷新本页选项 */
const editor = injectBomEditor();
const { materialMaintenanceVisible, materialMaintenanceView, catalogRefreshKey } = editor;
const { materialMaintenanceCategory, maintenanceCatalogId, maintenanceCatalogName } = editor;

// 关闭前要问编辑中的内容能否离开，所以把实例交给编辑器
function bindView(view: unknown) {
  materialMaintenanceView.value = view as typeof materialMaintenanceView.value;
}
</script>

<template>
  <AppWindowDialog
    v-model="materialMaintenanceVisible"
    title="品名维护"
    class="material-catalog-maintenance-dialog"
    :width="1100"
    height="80vh"
    fullscreen
    edge-to-edge
    destroy-on-close
    :close-on-click-modal="false"
    :before-close="editor.beforeMaterialMaintenanceClose"
  >
    <RawMaterialManagementView
      v-if="materialMaintenanceVisible"
      :ref="bindView"
      :fixed-category="materialMaintenanceCategory"
      :initial-catalog-id="maintenanceCatalogId"
      :initial-catalog-name="maintenanceCatalogName"
      from-bom
      @saved="catalogRefreshKey++"
    />
  </AppWindowDialog>
</template>
