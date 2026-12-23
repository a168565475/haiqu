<script setup lang="ts">
import { computed } from 'vue';
import ProductCatalogRow from '@/components/products/ProductCatalogRow.vue';
import { productCatalogFields } from '@/types/productCatalog';
import type { ProductEditor } from '../use-product-editor';

const { editor } = defineProps<{ editor: ProductEditor }>();
const { products, visibleProducts, canEdit, editorDisabled, options, productsLoading, productsError } = editor;
const { currentPage, totalPages, navigationLocked, updateProduct, removeProduct, changePage } = editor;

const emptyText = computed(() => {
  if (productsLoading.value) return '正在读取产品…';
  return productsError.value ? '读取产品失败，请重试。' : '暂无产品，可在上方新增。';
});
</script>

<template>
  <div class="min-h-0 flex-1 overflow-auto" tabindex="0" aria-label="产品表格滚动区域">
    <table class="product-table" aria-label="品名下的产品">
      <colgroup>
        <col class="w-130px" />
        <col class="w-130px" />
        <col class="w-200px" />
        <col class="w-110px" />
        <col class="w-110px" />
        <col class="w-190px" />
        <col class="w-190px" />
        <col class="w-190px" />
        <col class="w-56px" />
      </colgroup>
      <thead>
        <tr>
          <th v-for="field in productCatalogFields" :key="field.key" scope="col">{{ field.label }}</th>
          <th scope="col">颜色</th>
          <th scope="col">材质</th>
          <th scope="col">壁厚</th>
          <th scope="col" class="erp-list-sticky-action text-center!">{{ canEdit ? '操作' : '' }}</th>
        </tr>
      </thead>
      <tbody>
        <ProductCatalogRow
          v-for="product in visibleProducts"
          :key="product.key"
          :product="product"
          :can-change="canEdit"
          :disabled="editorDisabled"
          :units="options?.units ?? []"
          :scales="options?.scales ?? []"
          @update="updateProduct"
          @remove="removeProduct(product.key)"
        />
        <tr v-if="!products.length">
          <td colspan="9" class="h-120px text-center text-secondary">{{ emptyText }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <footer v-if="totalPages > 1" class="h-52px flex-y-center shrink-0 justify-between px-20px">
    <span class="text-secondary">共 {{ products.length }} 条，每页 50 条</span>
    <div class="flex-y-center gap-12px">
      <ElButton
        aria-label="上一页产品"
        :disabled="currentPage <= 1 || navigationLocked || productsLoading"
        @click="changePage(currentPage - 1)"
      >
        上一页
      </ElButton>
      <span>{{ currentPage }} / {{ totalPages }}</span>
      <ElButton
        class="ml-0!"
        aria-label="下一页产品"
        :disabled="currentPage >= totalPages || navigationLocked || productsLoading"
        @click="changePage(currentPage + 1)"
      >
        下一页
      </ElButton>
    </div>
  </footer>
</template>

<style scoped lang="scss">
.product-table {
  width: 100%;
  min-width: 1306px;
  border-spacing: 0;
  border-collapse: separate;
  table-layout: fixed;

  th {
    position: sticky;
    z-index: 2;
    top: 0;
    height: 40px;
    padding: 0 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    color: var(--erp-table-header-text);
    background: var(--erp-table-header-fill);
    font-weight: 600;
    text-align: left;
  }

  :deep(td) {
    padding: 6px 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    overflow-wrap: anywhere;
    vertical-align: middle;
  }

  :deep(.erp-list-sticky-action) {
    position: sticky;
    z-index: 1;
    right: 0;
    border-left: 1px solid var(--erp-table-grid);
    background: var(--erp-table-body-fill);
  }

  th.erp-list-sticky-action {
    z-index: 3;
    background: var(--erp-table-header-fill);
  }

  // 共用输入框里的“添加”在表格里每格一个，实心按钮太抢眼
  :deep(.add-option.erp-list-button--primary:not(:disabled)) {
    border-color: transparent;
    color: var(--erp-color-brand);
    background: transparent;
  }

  :deep(.option-delete) {
    border-color: transparent;
    background: transparent;
  }
}
</style>
