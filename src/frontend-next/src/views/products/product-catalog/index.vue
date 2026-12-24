<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { fetchProductCatalogOptions, fetchProductCatalogs, productCatalogError } from '@/api/productCatalog';
import { useListPage } from '@/hooks/use-list-page';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import { mergedSpan } from '@/components/list/merged-span';
import RowActions from '@/components/list/row-actions.vue';
import { useAuthStore } from '@/stores/auth';
import type { ProductCatalog, ProductCatalogOptions } from '@/types/productCatalog';
import { useOptions } from '../shared/use-options';
import CategoryDialog from './modules/category-dialog.vue';
import ProductDialog from './modules/product-dialog.vue';
import { useProductDelete } from './use-product-delete';

const auth = useAuthStore();
const can = (action: string) => computed(() => auth.hasPermission(`product_catalog.${action}_productcatalog`));
const canView = can('view');
const canAdd = can('add');
const canChange = can('change');

const list = useListPage<ProductCatalog, { q: string; category_id: string }>({
  filters: () => ({ q: '', category_id: '' }),
  ordering: '',
  fetch: ({ filters, page, pageSize }) =>
    fetchProductCatalogs({
      q: filters.q || undefined,
      category_id: filters.category_id || undefined,
      page,
      page_size: pageSize
    }),
  errorMessage: productCatalogError
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { options, optionsLoading, optionsError, loadOptions } = useOptions<ProductCatalogOptions>(
  { categories: [], units: [], scales: [] },
  fetchProductCatalogOptions,
  '主品类选项加载失败，产品列表仍可使用。'
);
const { remove } = useProductDelete(list.load);

const productVisible = ref(false);
const categoryVisible = ref(false);
const current = ref<ProductCatalog>();
const rowActions = computed(() =>
  canChange.value
    ? [
        { key: 'edit' as const, label: '编辑' },
        { key: 'delete' as const, label: '删除', danger: true }
      ]
    : [{ key: 'edit' as const, label: '查看' }]
);

function openProduct(product?: ProductCatalog) {
  current.value = product;
  productVisible.value = true;
}

/** 新产品排在自己的主品类里，新增后切到这个主品类才看得到 */
function handleSaved(categoryId: string) {
  if (current.value) return list.load();
  Object.assign(draft, { q: '', category_id: categoryId });
  return list.search();
}

/** 同一主品类、同一品名只写一次 */
function mergeRepeated({ column, rowIndex }: { column: { property?: string }; rowIndex: number }) {
  if (column.property === 'category_name') return mergedSpan(rows.value, rowIndex, row => row.category_id);
  if (column.property === 'name') return mergedSpan(rows.value, rowIndex, row => row.name_id);
  return undefined;
}
const rowClassName = ({ row, rowIndex }: { row: ProductCatalog; rowIndex: number }) =>
  rowIndex > 0 && rows.value[rowIndex - 1].category_id !== row.category_id ? 'is-category-start' : '';

const reloadAll = () => Promise.all([loadOptions(), list.load()]);
const colorText = (row: ProductCatalog) => row.colors.map(color => color.value).join('、') || '—';

onMounted(() => {
  if (canView.value) reloadAll();
});
</script>

<template>
  <p v-if="!canView" class="p-48px text-center text-secondary" role="alert">无权查看产品管理</p>
  <ListPage v-else title="产品管理">
    <template #filters>
      <ListFilters label="产品查询" @search="list.search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索产品" placeholder="品名、编码、货号、规格" @search="list.search" />
        <ElSelect
          v-model="draft.category_id"
          clearable
          filterable
          :loading="optionsLoading"
          aria-label="主品类"
          placeholder="主品类：全部"
          @change="list.search"
        >
          <ElOption v-for="item in options.categories" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </ListFilters>
    </template>
    <template #actions>
      <ElButton v-if="canAdd || canChange" data-action="categories" @click="categoryVisible = true">
        维护主品类
      </ElButton>
      <ElButton v-if="canAdd" class="ml-0!" type="primary" :icon="Plus" data-action="create" @click="openProduct()">
        新增产品
      </ElButton>
    </template>
    <template #notice>
      <div v-if="optionsError" class="text-warning" role="status">
        {{ optionsError }}
        <ElButton link type="primary" @click="loadOptions">重试</ElButton>
      </div>
    </template>

    <ListTable
      class="product-table"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="产品列表加载失败"
      :span-method="mergeRepeated"
      :row-class-name="rowClassName"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn
        prop="category_name"
        class-name="merged-cell category-cell"
        label="主品类"
        min-width="120"
        show-overflow-tooltip
      />
      <ElTableColumn prop="name" class-name="merged-cell" label="品名" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-600">{{ row.name }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品编码" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.product_code || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="货号" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.item_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ row.specification || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ colorText(row as ProductCatalog) }}</template>
      </ElTableColumn>
      <ElTableColumn label="单位" width="72">
        <template #default="{ row }">{{ row.unit || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="常规/定制" width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ row.scale || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" :width="canChange ? 136 : 80" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.name}操作`"
            :actions="rowActions"
            @select="$event === 'edit' ? openProduct(row as ProductCatalog) : remove(row as ProductCatalog)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的产品' : '暂无产品' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
        <ElButton v-else-if="canAdd" type="primary" @click="openProduct()">新增产品</ElButton>
      </template>
    </ListTable>

    <ProductDialog
      v-model="productVisible"
      :product="current"
      :readonly="Boolean(current) && !canChange"
      @saved="handleSaved"
    />
    <CategoryDialog v-model="categoryVisible" :can-add="canAdd" :can-change="canChange" @changed="reloadAll" />
  </ListPage>
</template>

<style scoped lang="scss">
:deep(.product-table) {
  // 合并后的格子可能有几十行高，文字跟着滚动，始终看得到是哪个品类、品名
  .el-table__body td.merged-cell {
    padding: 0;
    border-right: 1px solid var(--el-table-border-color);
    vertical-align: top;

    .cell {
      position: sticky;
      top: 0;
      line-height: 47px;
    }
  }

  // 前面的格子被合并掉时，这一行的第一格不是最左边那列，不需要表格的左留白
  .el-table__body td:first-child:not(.category-cell) .cell {
    padding-left: 10px;
  }

  .is-category-start > td.el-table__cell {
    box-shadow: inset 0 1px 0 var(--erp-color-control-border);
  }
}
</style>
