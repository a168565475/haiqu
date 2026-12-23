<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { fetchProductCatalogOptions, fetchProductCatalogs, productCatalogError } from '@/api/productCatalog';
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

/** 新产品排在最前；带着筛选条件可能看不到，先清掉 */
const handleSaved = () => (current.value ? list.load() : list.reset());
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
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="产品列表加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="category_name" label="主品类" min-width="120" show-overflow-tooltip />
      <ElTableColumn label="品名" min-width="180" show-overflow-tooltip>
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
