<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { fetchProductCatalogOptions, productCatalogError } from '@/api/productCatalog';
import { useListPage } from '@/hooks/use-list-page';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import { useAuthStore } from '@/stores/auth';
import type { ProductCatalog, ProductCatalogOptions } from '@/types/productCatalog';
import { useOptions } from '../shared/use-options';
import CategoryDialog from './modules/category-dialog.vue';
import ProductDialog from './modules/product-dialog.vue';
import TreeNode from './modules/tree-node.vue';
import { categoryRowId, fetchAllProducts, treeRows } from './product-tree';
import type { TreeRow } from './product-tree';
import { useProductDelete } from './use-product-delete';

const auth = useAuthStore();
const can = (action: string) => computed(() => auth.hasPermission(`product_catalog.${action}_productcatalog`));
const canView = can('view');
const canAdd = can('add');
const canChange = can('change');

const list = useListPage<ProductCatalog, { q: string; category_id: string }>({
  filters: () => ({ q: '', category_id: '' }),
  ordering: '',
  fetch: ({ filters }) =>
    fetchAllProducts({ q: filters.q || undefined, category_id: filters.category_id || undefined }),
  errorMessage: productCatalogError
});
const { rows: products, total, loading, error, draft, state, hasFilters } = list;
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

/** 收起来的主品类和品名 */
const closed = ref(new Set<string>());
const rows = computed(() => treeRows(products.value, closed.value));
const allClosed = computed(() => products.value.every(item => closed.value.has(categoryRowId(item))));
function toggle(id: string) {
  const next = new Set(closed.value);
  if (!next.delete(id)) next.add(id);
  closed.value = next;
}
function toggleAll() {
  closed.value = new Set(allClosed.value ? [] : products.value.map(categoryRowId));
}
// 换了查询条件就全部展开，查到的产品不会藏在收起的主品类里
watch(
  () => [state.filters.q, state.filters.category_id],
  () => {
    closed.value = new Set();
  }
);
const rowClassName = ({ row }: { row: TreeRow }) => (row.level ? '' : 'is-category');
/** ElTableColumn 的 row 没有类型，在模板里先标明 */
const asRow = (row: unknown) => row as TreeRow;

const reloadAll = () => Promise.all([loadOptions(), list.load()]);
/** 主品类、有好几个产品的品名，这些格子留空；产品没填的写横线 */
const textOf = (row: TreeRow, read: (product: ProductCatalog) => string) =>
  row.product ? read(row.product) || '—' : '';
const colorText = (product: ProductCatalog) => product.colors.map(color => color.value).join('、');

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
      <ElButton v-if="products.length" data-action="toggle-all" @click="toggleAll">
        {{ allClosed ? '全部展开' : '全部收起' }}
      </ElButton>
      <ElButton v-if="canAdd || canChange" class="ml-0!" data-action="categories" @click="categoryVisible = true">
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
      whole
      :row-class-name="rowClassName"
      @retry="list.load"
    >
      <ElTableColumn class-name="tree-cell" label="主品类 / 品名 / 货号" min-width="320">
        <template #default="{ row }"><TreeNode :row="asRow(row)" @toggle="toggle(row.id)" /></template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ textOf(asRow(row), item => item.specification) }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ textOf(asRow(row), colorText) }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品编码" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ textOf(asRow(row), item => item.product_code) }}</template>
      </ElTableColumn>
      <ElTableColumn label="单位" width="72">
        <template #default="{ row }">{{ textOf(asRow(row), item => item.unit) }}</template>
      </ElTableColumn>
      <ElTableColumn label="常规/定制" width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ textOf(asRow(row), item => item.scale) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" :width="canChange ? 136 : 80" fixed="right">
        <template #default="{ row }">
          <RowActions
            v-if="row.product"
            :label="`${row.product.name}操作`"
            :actions="rowActions"
            @select="$event === 'edit' ? openProduct(row.product) : remove(row.product)"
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
  .tree-cell {
    position: relative;
  }

  // 主品类一行铺底色；往下滚时停在最上面，始终看得到是哪个主品类
  .is-category > td.el-table__cell {
    position: sticky;
    z-index: 3;
    top: 0;
    background: var(--erp-color-subtle);
  }

  // 操作列固定在右边，要盖住从下面滚上来的按钮
  .is-category > td.el-table-fixed-column--right {
    z-index: 4;
  }
}
</style>
