<script setup lang="ts">
import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListPage from '@/components/list/list-page.vue';
import DictionaryPanel from './modules/dictionary-panel.vue';
import ItemDialogs from './modules/item-dialogs.vue';
import ParameterDialogs from './modules/parameter-dialogs.vue';
import ParameterTable from './modules/parameter-table.vue';
import TypeDialogs from './modules/type-dialogs.vue';
import { permissions } from './reference-text';
import type { ReferenceSection } from './reference-text';
import { useItemManager } from './use-item-manager';
import { useParameterEditor } from './use-parameter-editor';
import { useReferenceData } from './use-reference-data';
import { useTypeEditor } from './use-type-editor';

/** 系统配置里“字典配置”和“业务参数”各开一半，直接打开网址时显示全部 */
const props = withDefaults(defineProps<{ section?: ReferenceSection }>(), { section: 'all' });

const data = useReferenceData(props.section);
const { can, canViewPage, canPublish, loading, loadError, dictionaryTypes, systemParameters, summary } = data;
const { loadPage, exportConfiguration } = data;
const typeEditor = useTypeEditor(data);
const itemManager = useItemManager(data);
const parameterEditor = useParameterEditor(data);
const { typeDialogVisible, typeSaving, sortDialogVisible, sortSaving, openTypeEditor, openSortDialog } = typeEditor;
const { itemDialogVisible, itemSaving, itemActionPending, managedType, openItemManager, openCreateItem } = itemManager;
const { parameterDialogVisible, parameterSaving, publishDialogVisible, publishSaving } = parameterEditor;
const { openParameterEditor, openPublishDialog } = parameterEditor;

const parameterListVisible = ref(false);
const title = props.section === 'dictionary' ? '字典配置' : '字典与业务参数';

function canClose() {
  const saving = [typeSaving, itemSaving, itemActionPending, parameterSaving, publishSaving, sortSaving];
  if (saving.some(item => item.value)) {
    ElMessage.warning('正在处理配置变更，请稍后再关闭。');
    return false;
  }
  const editing = [
    typeDialogVisible,
    itemDialogVisible,
    parameterDialogVisible,
    publishDialogVisible,
    sortDialogVisible
  ];
  if (editing.some(item => item.value)) {
    ElMessage.warning('请先保存或取消当前编辑，再关闭配置窗口。');
    return false;
  }
  return true;
}
defineExpose({ canClose });
</script>

<template>
  <section class="h-full min-h-0" data-testid="reference-settings-page">
    <div v-if="!canViewPage" class="flex-col-center gap-8px p-48px">
      <h1 class="text-16px font-600">无配置权限</h1>
      <p class="text-secondary">当前账号无法查看或维护系统配置，请联系管理员申请相应权限。</p>
    </div>
    <div v-else-if="loadError" class="flex-col-center gap-12px p-48px" role="alert">
      <h2 class="text-15px font-600">配置加载失败</h2>
      <p class="text-secondary">{{ loadError }}</p>
      <ElButton type="primary" @click="loadPage">重新加载</ElButton>
    </div>
    <ElSkeleton v-else-if="loading" :rows="10" animated />
    <ListPage
      v-else-if="section === 'parameters'"
      :title="`业务参数（共 ${systemParameters.length} 项）`"
      data-testid="parameters-section"
    >
      <template #actions>
        <ElButton @click="exportConfiguration">导出配置</ElButton>
        <ElButton v-if="canPublish" class="ml-0!" type="primary" @click="openPublishDialog">发布配置</ElButton>
      </template>
      <div class="min-h-0 flex-1 overflow-auto px-20px pb-16px">
        <ParameterTable
          :parameters="systemParameters"
          :can-edit="can(permissions.changeParameter)"
          @edit="openParameterEditor"
        />
      </div>
    </ListPage>
    <DictionaryPanel
      v-else
      :data="data"
      :title="title"
      :show-related="section === 'all'"
      @edit-type="openTypeEditor"
      @manage-items="openItemManager"
      @create-item="openCreateItem(managedType)"
      @sort="openSortDialog"
      @publish="openPublishDialog"
      @open-parameters="parameterListVisible = true"
    />

    <AppWindowDialog v-if="section === 'all'" v-model="parameterListVisible" title="全部业务参数" :width="760">
      <ParameterTable
        :parameters="systemParameters"
        :can-edit="can(permissions.changeParameter)"
        @edit="openParameterEditor"
      />
    </AppWindowDialog>
    <TypeDialogs :editor="typeEditor" />
    <ItemDialogs
      :manager="itemManager"
      :types="dictionaryTypes"
      :can-add="can(permissions.addItem)"
      :can-edit="can(permissions.changeItem)"
    />
    <ParameterDialogs :editor="parameterEditor" :summary="summary" />
  </section>
</template>
