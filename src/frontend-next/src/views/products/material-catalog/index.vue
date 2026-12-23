<script setup lang="ts">
import { computed } from 'vue';
import { Search } from '@element-plus/icons-vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';
import CatalogLayout from '../shared/catalog-layout.vue';
import NameList from '../shared/name-list.vue';
import AttributeEditor from './modules/attribute-editor.vue';
import { useCatalogDetail } from './use-catalog-detail';
import { useCatalogList } from './use-catalog-list';
import { useCatalogOptions } from './use-catalog-options';
import { useCatalogSave } from './use-catalog-save';

/** fixedCategory：生产资料页嵌入时只维护一个分区 */
const props = defineProps<{ fixedCategory?: string }>();

const detail = useCatalogDetail(props);
const {
  canView,
  canAdd,
  canChange,
  canEdit,
  catalog,
  template,
  selectedId,
  addingName,
  saving,
  collecting,
  detailLoading,
  detailError,
  saveError,
  versionWarning,
  navigationLocked,
  editingDisabled,
  hasUnsavedChanges,
  canLeave
} = detail;
const list = useCatalogList(props, detail);
const {
  category,
  categoryOptions,
  search,
  names,
  page,
  totalPages,
  optionsLoading,
  listLoading,
  optionsError,
  listError,
  initialize,
  selectCatalog,
  changeCategory,
  resetCatalogFilters,
  searchNames,
  applyCatalogFilters,
  changePage,
  reloadList
} = list;
const options = useCatalogOptions(detail);
const { templateOptions, startName, changeTemplate, saveDraft, deleteName } = useCatalogSave(detail, list);

const sideDisabled = computed(() => optionsLoading.value || navigationLocked.value);

// 切品名时已经单独确认过，这里只登记“现在有没有没存的”
useUnsavedChanges(() => hasUnsavedChanges.value || navigationLocked.value);
defineExpose({ canLeave });
</script>

<template>
  <p v-if="!canView" class="p-48px text-center text-secondary" role="alert">无权查看原料管理</p>
  <div v-else-if="optionsError" class="flex-col-center gap-12px p-48px" role="alert">
    <p>{{ optionsError }}</p>
    <ElButton type="primary" @click="initialize">重新加载</ElButton>
  </div>
  <CatalogLayout v-else label="原料管理" side-label="品名列表">
    <template #side>
      <MaterialCatalogSelect
        :model-value="category"
        v-bind="{ ariaLabel: '原料类别' }"
        :options="categoryOptions"
        :placeholder="optionsLoading ? '加载分类中…' : '暂无分类'"
        :disabled="Boolean(fixedCategory) || sideDisabled"
        @change="changeCategory"
      />
      <ElInput
        v-model="search"
        aria-label="搜索品名"
        placeholder="搜索品名"
        :prefix-icon="Search"
        :disabled="sideDisabled"
        @input="searchNames"
      />
      <div class="flex gap-8px">
        <ElButton class="flex-1" type="primary" plain :disabled="sideDisabled" @click="applyCatalogFilters">
          查询
        </ElButton>
        <ElButton class="flex-1 ml-0!" :disabled="sideDisabled" @click="resetCatalogFilters">重置</ElButton>
      </div>
      <ElButton
        v-if="canAdd"
        type="primary"
        data-testid="create-name"
        :disabled="!category || sideDisabled"
        @click="startName"
      >
        新增品名
      </ElButton>
      <div v-if="listError" class="text-danger" role="alert">
        {{ listError }}
        <ElButton link type="primary" :disabled="navigationLocked" @click="reloadList">重试</ElButton>
      </div>
      <NameList
        label="原料品名列表"
        :items="names"
        :selected-id="selectedId"
        :loading="listLoading"
        :empty-text="optionsLoading || listError ? '' : '暂无品名'"
        :select-disabled="navigationLocked || listLoading"
        :can-delete="canChange"
        :delete-disabled="navigationLocked || listLoading"
        @select="selectCatalog"
        @remove="deleteName"
      />
      <div v-if="totalPages > 1" class="flex-y-center justify-between">
        <ElButton
          size="small"
          aria-label="上一页品名"
          :disabled="page <= 1 || navigationLocked || listLoading"
          @click="changePage(page - 1)"
        >
          上一页
        </ElButton>
        <span>{{ page }} / {{ totalPages }}</span>
        <ElButton
          size="small"
          aria-label="下一页品名"
          :disabled="page >= totalPages || navigationLocked || listLoading"
          @click="changePage(page + 1)"
        >
          下一页
        </ElButton>
      </div>
    </template>

    <div class="catalog-detail min-h-0 flex-col flex-1" :data-catalog-id="catalog?.id" :aria-busy="detailLoading">
      <header class="min-h-52px flex-y-center flex-wrap gap-12px border-b-1 border-line border-solid px-20px py-8px">
        <h1 class="text-16px font-600">原料管理</h1>
        <template v-if="catalog">
          <ElInput
            v-model="catalog.name"
            class="w-240px!"
            :aria-label="addingName ? '新品名' : '品名'"
            placeholder="输入品名"
            :readonly="!canEdit"
            :disabled="editingDisabled"
          />
          <MaterialCatalogSelect
            v-if="addingName && templateOptions.length > 1"
            class="w-160px!"
            :model-value="catalog.template_key"
            v-bind="{ ariaLabel: '品名模板' }"
            :options="templateOptions"
            :disabled="!canEdit || editingDisabled"
            @change="changeTemplate"
          />
          <ElButton
            v-if="canEdit"
            class="ml-auto"
            type="primary"
            data-testid="save-catalog"
            :disabled="editingDisabled || listLoading"
            @click="saveDraft"
          >
            {{ saving || collecting ? '保存中…' : '保存' }}
          </ElButton>
        </template>
      </header>
      <div class="min-h-0 flex-1 overflow-y-auto">
        <div v-if="versionWarning" class="px-20px pt-12px text-warning" data-testid="version-warning" role="alert">
          {{ versionWarning }}
          <ElButton
            link
            type="primary"
            data-testid="reload-detail"
            :disabled="navigationLocked || detailLoading"
            @click="selectCatalog(selectedId, true)"
          >
            重新读取
          </ElButton>
        </div>
        <div v-if="detailError" class="px-20px pt-12px text-danger" role="alert">
          {{ detailError }}
          <ElButton
            link
            type="primary"
            :disabled="navigationLocked || detailLoading"
            @click="selectCatalog(selectedId, true)"
          >
            重试
          </ElButton>
        </div>
        <p v-if="saveError" class="px-20px pt-12px text-danger" role="alert">{{ saveError }}</p>
        <p v-if="detailLoading && !catalog" class="p-48px text-center text-secondary" role="status">正在读取属性…</p>
        <AttributeEditor v-if="catalog && template" :detail="detail" :options="options" />
        <p v-else-if="catalog" class="px-20px pt-12px text-danger" role="alert">
          找不到该品名的属性模板，请刷新分类定义。
        </p>
        <p v-else-if="!detailLoading && !detailError" class="p-48px text-center text-secondary">
          {{ optionsLoading || listLoading ? '加载中…' : '选择或新增品名，维护属性选项。' }}
        </p>
      </div>
    </div>
  </CatalogLayout>
</template>
