<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue';
import { FullScreen, Plus } from '@element-plus/icons-vue';
import { usePageActive } from '@/composables/usePageActive';
import { bomCatalogCategories } from '@/components/products/materialSelection';
import { injectBomEditor } from '../use-bom-editor';
import MaterialTable from './material-table.vue';

const editor = injectBomEditor();
const { bom, activeSection, canEdit, materialReferenceHint, tableFullscreen, editorReferenceOptionsError } = editor;
const { lineDrawerVisible, materialMaintenanceVisible, addCatalogLine, openMaterialMaintenance } = editor;
const pageActive = usePageActive();

const canMaintain = computed(() => Boolean(activeSection.value && bomCatalogCategories[activeSection.value.title]));
const showReferenceError = computed(
  () =>
    Boolean(editorReferenceOptionsError.value) &&
    ['辅料类', '面料类', '裁剪明细'].includes(activeSection.value?.title || '')
);
/** 从 Excel 导入时保留的合计行，管材按规则自动算，不再显示 */
const calculationRows = computed(() => {
  const section = activeSection.value;
  if (!section?.id || section.section_type === 'PROFILE') return [];
  const saved = bom.value?.sections.find(item => item.id === section.id);
  return (saved?.calculation_rows ?? []).slice(0, 3).map(row => ({
    number: row.source_row_number,
    text: Object.values(row.raw_values).filter(Boolean).slice(0, 4).join(' · ') || '已保留计算公式'
  }));
});

function closeFullscreen(event: KeyboardEvent) {
  const dialogOpen = lineDrawerVisible.value || materialMaintenanceVisible.value;
  if (event.key === 'Escape' && pageActive.value && !dialogOpen) tableFullscreen.value = false;
}

onMounted(() => window.addEventListener('keydown', closeFullscreen));
onBeforeUnmount(() => window.removeEventListener('keydown', closeFullscreen));
</script>

<template>
  <div class="h-full min-h-0 flex-col">
    <div class="min-h-48px flex-y-center shrink-0 gap-12px px-16px py-8px">
      <span class="min-w-0 flex-1 text-secondary">{{ materialReferenceHint }}</span>
      <ElButton v-if="canEdit && canMaintain" @click="openMaterialMaintenance">维护配置</ElButton>
      <ElButton :icon="FullScreen" @click="tableFullscreen = !tableFullscreen">
        {{ tableFullscreen ? '退出全屏' : '全屏' }}
      </ElButton>
      <ElButton v-if="canEdit" type="primary" :icon="Plus" @click="addCatalogLine">添加材料</ElButton>
    </div>
    <ElAlert
      v-if="showReferenceError"
      class="reference-options-error shrink-0"
      type="error"
      :title="editorReferenceOptionsError"
      show-icon
      :closable="false"
    >
      <ElButton size="small" @click="editor.ensureEditorReferenceOptions">重新加载生产维护数据</ElButton>
    </ElAlert>
    <div class="min-h-0 flex-1 border-t-1 border-line border-solid"><MaterialTable /></div>
    <dl v-if="calculationRows.length" class="shrink-0 border-t-1 border-line border-solid px-16px py-8px">
      <div v-for="row in calculationRows" :key="row.number" class="flex gap-12px">
        <dt class="shrink-0 text-secondary">Excel 原表第 {{ row.number }} 行</dt>
        <dd class="min-w-0 truncate">{{ row.text }}</dd>
      </div>
    </dl>
  </div>
</template>
