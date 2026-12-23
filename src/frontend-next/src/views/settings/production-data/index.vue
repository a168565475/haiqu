<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import MaterialCatalogPage from '@/views/products/material-catalog/index.vue';
import CategoryNav from '../shared/category-nav.vue';
import GroupTabs from './modules/group-tabs.vue';
import PublicOptions from './modules/public-options.vue';
import RecordDialog from './modules/record-dialog.vue';
import RecordPanel from './modules/record-panel.vue';
import TubeFormulas from './modules/tube-formulas.vue';
import { useProductionNav } from './use-production-nav';
import { useProductionRecords } from './use-production-records';
import { useRecordEditor } from './use-record-editor';

const publicOptionsRef = ref<InstanceType<typeof PublicOptions>>();
const formulasRef = ref<InstanceType<typeof TubeFormulas>>();
const catalogRef = ref<InstanceType<typeof MaterialCatalogPage>>();

const nav = useProductionNav(canClose);
const {
  can,
  canViewPage,
  canViewAnyCategory,
  publicDefinitionsLoading,
  publicDefinitionsError,
  groups,
  selectedGroupKey,
  selectedGroup,
  selectedKey,
  selectedItem,
  selectedCategory,
  visibleItems,
  changingView,
  loadPublicDefinitions,
  selectGroup,
  selectCategory,
  selectRelatedCategory,
  openFirstGroup
} = nav;
const list = useProductionRecords(nav);
const { summary, pendingActions, reloadAll } = list;
const editor = useRecordEditor(nav, list);
const { dialogVisible, saving, openCreate, openEdit } = editor;

const navItems = computed(() =>
  visibleItems.value.map(item => {
    if (item.kind === 'existing') {
      const count = summary.value.category_counts[item.category.countKey] || 0;
      return { key: item.key, label: item.label, count };
    }
    return { key: item.key, label: item.label, count: item.kind === 'formula' ? 3 : undefined };
  })
);
const emptyText = computed(() => (publicDefinitionsLoading.value ? '正在加载配置…' : '当前分区暂无可查看的配置'));

/** 换设置项、关窗口之前：正在编辑的先处理完 */
async function canClose(): Promise<boolean> {
  if (formulasRef.value && !formulasRef.value.canClose()) return false;
  if (publicOptionsRef.value && !publicOptionsRef.value.canClose()) return false;
  if (saving.value || pendingActions.value) {
    ElMessage.warning('生产资料操作进行中，请稍候再关闭。');
    return false;
  }
  if (dialogVisible.value) {
    ElMessage.warning('请先保存或取消当前生产资料编辑。');
    return false;
  }
  return catalogRef.value ? catalogRef.value.canLeave() : true;
}

useUnsavedChanges(() => dialogVisible.value || saving.value);
onMounted(async () => {
  if (!canViewPage.value) return;
  openFirstGroup();
  await Promise.all([loadPublicDefinitions(), canViewAnyCategory.value ? reloadAll() : undefined]);
});
defineExpose({ canClose });
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-12px" data-testid="production-data-page">
    <div v-if="!canViewPage" class="flex-col-center gap-8px p-48px">
      <h1 class="text-16px font-600">无生产资料权限</h1>
      <p class="text-secondary">当前账号无法查看生产维护，请联系管理员分配相应权限。</p>
    </div>
    <template v-else>
      <GroupTabs :groups="groups" :selected="selectedGroupKey" :disabled="changingView" @select="selectGroup" />
      <ElAlert v-if="publicDefinitionsError" class="flex-none" type="error" :closable="false" show-icon>
        <template #title>
          {{ publicDefinitionsError }}
          <ElButton link type="primary" :loading="publicDefinitionsLoading" @click="loadPublicDefinitions">
            重新加载属性导航
          </ElButton>
        </template>
      </ElAlert>
      <div class="min-h-0 flex flex-1 gap-12px">
        <CategoryNav
          :title="selectedGroup.label"
          :items="navItems"
          :selected="selectedKey"
          :disabled="changingView"
          :empty-text="emptyText"
          @select="selectCategory"
        />
        <div class="min-w-0 flex-1">
          <PublicOptions
            v-if="selectedItem?.kind === 'public'"
            ref="publicOptionsRef"
            :category-key="selectedItem.categoryKey"
            :template-key="selectedItem.templateKey"
            :scope="selectedItem.scope"
            :field-key="selectedItem.fieldKey"
            @open-existing="selectRelatedCategory"
          />
          <MaterialCatalogPage
            v-else-if="selectedItem?.kind === 'catalog'"
            ref="catalogRef"
            :key="selectedGroup.catalogCategory"
            :fixed-category="selectedGroup.catalogCategory"
          />
          <TubeFormulas
            v-else-if="selectedItem?.kind === 'formula'"
            ref="formulasRef"
            :can-edit="can('reference_data.change_tubeshape')"
          />
          <RecordPanel
            v-else-if="selectedCategory"
            :category="selectedCategory"
            :list="list"
            @create="openCreate"
            @edit="openEdit"
          />
          <p v-else class="p-48px text-center text-secondary">{{ emptyText }}</p>
        </div>
      </div>
      <RecordDialog :editor="editor" :category-key="selectedKey" />
    </template>
  </section>
</template>
