<script setup lang="ts">
import { computed, nextTick, ref } from 'vue';
import { ArrowDown, Search } from '@element-plus/icons-vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';
import CatalogLayout from '../shared/catalog-layout.vue';
import NameList from '../shared/name-list.vue';
import ProductTable from './modules/product-table.vue';
import { useMainCategory } from './use-main-category';
import { useProductEditor } from './use-product-editor';
import { useProductNames } from './use-product-names';
import { useProductSave } from './use-product-save';

const editor = useProductEditor();
const {
  canView,
  canAdd,
  canChange,
  canEdit,
  canCreateRow,
  category,
  selected,
  draftName,
  products,
  productsLoading,
  saving,
  productsError,
  saveError,
  versionWarning,
  navigationLocked,
  editorOpen,
  editorDisabled,
  hasUnsavedChanges,
  canLeave,
  bindNameInput,
  startProduct
} = editor;
const list = useProductNames(editor);
const {
  categoryControlKey,
  categoryOptions,
  nameItems,
  search,
  optionsLoading,
  namesLoading,
  optionsError,
  namesError,
  initialize,
  changeCategory,
  selectName,
  applyCatalogFilters,
  searchNames,
  reloadEditor,
  retryNames,
  startName
} = list;
const { manageCategory } = useMainCategory(editor, list);
const { saveDraft, deleteName } = useProductSave(editor, list);

const sideDisabled = computed(() => optionsLoading.value || navigationLocked.value);
const emptyText = computed(() => {
  if (optionsLoading.value || namesError.value) return '';
  return search.value ? '没有匹配品名，请调整搜索。' : '暂无品名';
});

const detailRoot = ref<HTMLElement>();
async function addProduct() {
  startProduct();
  await nextTick();
  detailRoot.value?.querySelector<HTMLElement>('[data-new-product]:last-child input')?.focus();
}

// 切品名时已经单独确认过，这里只登记“现在有没有没存的”
useUnsavedChanges(() => hasUnsavedChanges.value || navigationLocked.value);
defineExpose({ canLeave });
</script>

<template>
  <p v-if="!canView" class="p-48px text-center text-secondary" role="alert">无权查看产品管理</p>
  <div v-else-if="optionsError" class="flex-col-center gap-12px p-48px" role="alert">
    <p>{{ optionsError }}</p>
    <ElButton type="primary" @click="initialize">重新加载</ElButton>
  </div>
  <CatalogLayout v-else label="产品管理" side-label="产品品名">
    <template #side>
      <div class="flex gap-8px">
        <MaterialCatalogSelect
          :key="categoryControlKey"
          class="min-w-0 flex-1"
          :model-value="category"
          v-bind="{ ariaLabel: '产品类别' }"
          :options="categoryOptions"
          :disabled="sideDisabled"
          @change="changeCategory"
        >
          <template #option="{ option }">
            <span class="min-w-0 flex-1 ellipsis-text">{{ option.label }}</span>
            <span class="text-12px text-secondary" :data-category-count="option.value">
              {{ categoryOptions.find(item => item.value === option.value)?.count ?? 0 }}
            </span>
          </template>
        </MaterialCatalogSelect>
        <ElDropdown v-if="canAdd || canChange" trigger="click" placement="bottom-end" @command="manageCategory">
          <ElButton class="px-8px!" aria-label="维护主品类" :disabled="sideDisabled || namesLoading || productsLoading">
            维护
            <ElIcon><ArrowDown /></ElIcon>
          </ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem v-if="canAdd" command="create">新增主品类</ElDropdownItem>
              <ElDropdownItem v-if="canChange" command="rename" :disabled="!category">修改主品类名称</ElDropdownItem>
              <ElDropdownItem v-if="canChange" command="delete" divided :disabled="!category">
                删除主品类
              </ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
      </div>
      <ElInput
        v-model="search"
        aria-label="搜索品名"
        placeholder="搜索品名"
        :prefix-icon="Search"
        :disabled="sideDisabled"
        @input="searchNames"
      />
      <div class="flex gap-8px">
        <ElButton
          class="flex-1"
          type="primary"
          plain
          data-action="search"
          :disabled="sideDisabled"
          @click="applyCatalogFilters()"
        >
          查询
        </ElButton>
        <ElButton class="flex-1 ml-0!" :disabled="sideDisabled" @click="applyCatalogFilters(true)">重置</ElButton>
      </div>
      <ElButton
        v-if="canAdd"
        type="primary"
        data-action="add-name"
        :disabled="sideDisabled || namesLoading || !category"
        @click="startName"
      >
        新增品名
      </ElButton>
      <div v-if="namesError" class="text-danger" role="alert">
        {{ namesError }}
        <ElButton link type="primary" :disabled="navigationLocked" @click="retryNames">重试</ElButton>
      </div>
      <NameList
        label="品名列表"
        :items="nameItems"
        :selected-id="selected?.id ?? ''"
        :loading="namesLoading"
        :empty-text="emptyText"
        :select-disabled="navigationLocked"
        :can-delete="canChange"
        :delete-disabled="navigationLocked || namesLoading || productsLoading"
        @select="selectName"
        @remove="deleteName"
      />
    </template>

    <div
      ref="detailRoot"
      class="min-h-0 flex-col flex-1"
      data-testid="product-detail"
      :data-detail-id="selected?.id"
      :aria-busy="productsLoading"
    >
      <header class="min-h-52px flex-y-center flex-wrap gap-12px border-b-1 border-line border-solid px-20px py-8px">
        <h1 class="text-16px font-600">产品管理</h1>
        <template v-if="editorOpen">
          <ElInput
            :ref="bindNameInput"
            v-model="draftName"
            class="w-240px!"
            aria-label="品名"
            placeholder="输入品名"
            maxlength="200"
            :readonly="!canEdit"
            :disabled="editorDisabled"
          />
          <span class="text-secondary">{{ products.length }} 条产品</span>
          <div class="ml-auto flex gap-8px">
            <ElButton v-if="canCreateRow" data-action="add-product" :disabled="editorDisabled" @click="addProduct">
              新增产品
            </ElButton>
            <ElButton
              v-if="canEdit"
              class="ml-0!"
              type="primary"
              data-action="save-draft"
              :loading="saving"
              :disabled="editorDisabled || Boolean(versionWarning)"
              @click="saveDraft"
            >
              保存
            </ElButton>
          </div>
        </template>
      </header>
      <div v-if="versionWarning" class="px-20px py-8px text-warning" role="alert">
        {{ versionWarning }}
        <ElButton
          link
          type="primary"
          data-action="reload"
          :disabled="navigationLocked || productsLoading"
          @click="reloadEditor"
        >
          重新读取
        </ElButton>
      </div>
      <div v-if="productsError" class="px-20px py-8px text-danger" role="alert">
        {{ productsError }}
        <ElButton link type="primary" :disabled="navigationLocked || productsLoading" @click="reloadEditor">
          重试
        </ElButton>
      </div>
      <p v-if="saveError && saveError !== versionWarning" class="px-20px py-8px text-danger" role="alert">
        {{ saveError }}
      </p>
      <ProductTable v-if="editorOpen" :editor="editor" />
      <p v-else class="p-48px text-center text-secondary">
        {{ optionsLoading || namesLoading ? '加载中…' : '选择或新增品名，维护产品。' }}
      </p>
    </div>
  </CatalogLayout>
</template>
