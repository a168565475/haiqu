<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchProductOptions, fetchProducts } from '@/api/products';
import { useListPage } from '@/hooks/use-list-page';
import { useTableOrder } from '@/hooks/use-table-order';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { ProductInformation, ProductOrdering, ProductScale, ProductStatus } from '@/types/product';
import { fieldErrorMessage } from '../shared/field-error';
import { useOptions } from '../shared/use-options';
import ProductDialog from './modules/product-dialog.vue';

const auth = useAuthStore();
const can = (action: string) =>
  auth.user?.is_superuser === true || auth.hasPermission(`products.${action}_productinformation`);
const canViewPage = computed(() => can('view'));

const newFilters = () => ({ q: '', category: '', scale: '', status: '' });
const list = useListPage<ProductInformation, ReturnType<typeof newFilters>, ProductOrdering>({
  filters: newFilters,
  ordering: 'product_number',
  fetch: ({ filters, page, pageSize, ordering }) =>
    fetchProducts({
      page,
      page_size: pageSize,
      q: filters.q || undefined,
      category_id: filters.category || undefined,
      scale: filters.scale as ProductScale | '',
      status: filters.status as ProductStatus | '',
      ordering
    }),
  errorMessage: error => fieldErrorMessage(error, '产品信息加载失败，请重试。')
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { tableKey, defaultSort, handleSortChange, changeOrdering, reset } = useTableOrder(list);
const { options, optionsLoading, optionsError, loadOptions } = useOptions(
  { categories: [], units: [], items: [] },
  fetchProductOptions,
  '筛选选项加载失败，产品列表仍可使用。'
);

const dialogVisible = ref(false);
const editingId = ref<string>();
const reloadAll = () => Promise.all([loadOptions(), list.load()]);

function openDialog(id?: string) {
  editingId.value = id;
  dialogVisible.value = true;
}

async function handleSaved() {
  await list.load();
  if (error.value) ElMessage.warning('产品已保存，但列表刷新失败；请点击刷新查看最新结果。');
}

onMounted(() => {
  if (canViewPage.value) reloadAll();
});
</script>

<template>
  <div v-if="!canViewPage" class="flex-col-center gap-8px p-48px" data-testid="product-no-permission">
    <h1 class="text-16px font-600">无权查看产品信息</h1>
    <p class="text-secondary">请联系管理员开通“产品信息查看”权限后重试。</p>
  </div>
  <ListPage v-else title="产品信息" data-testid="product-information-page">
    <template #filters>
      <ListFilters label="产品筛选" @search="list.search" @reset="reset">
        <ListSearch
          v-model="draft.q"
          label="搜索品号、产品编码、品名、规格、货号"
          placeholder="搜索品号、品名、货号等"
          @search="list.search"
        />
        <ElSelect
          v-model="draft.category"
          aria-label="类别"
          placeholder="类别：全部"
          clearable
          filterable
          :loading="optionsLoading"
        >
          <ElOption v-for="item in options.categories" :key="item.id" :label="item.category_name" :value="item.id" />
        </ElSelect>
        <ElSelect v-model="draft.scale" aria-label="规模" placeholder="规模：全部" clearable>
          <ElOption label="定制" value="CUSTOM" />
          <ElOption label="常规" value="REGULAR" />
        </ElSelect>
        <ElSelect v-model="draft.status" aria-label="状态" placeholder="状态：全部" clearable>
          <ElOption label="正常" value="ACTIVE" />
          <ElOption label="废弃" value="INACTIVE" />
        </ElSelect>
      </ListFilters>
    </template>
    <template #actions>
      <ElSelect
        class="w-160px!"
        :model-value="state.ordering"
        aria-label="产品排序"
        @update:model-value="changeOrdering"
      >
        <ElOption label="排序：品号升序" value="product_number" />
        <ElOption label="排序：品号降序" value="-product_number" />
        <ElOption label="排序：最近更新" value="-updated_at" />
        <ElOption label="排序：最早更新" value="updated_at" />
      </ElSelect>
      <ElButton :loading="loading" @click="reloadAll">刷新</ElButton>
      <ElButton v-if="can('add')" class="ml-0!" type="primary" data-action="create" @click="openDialog()">
        新增产品
      </ElButton>
    </template>
    <template #notice>
      <div v-if="optionsError" class="text-warning" role="status">
        {{ optionsError }}
        <ElButton link type="primary" @click="loadOptions">重试选项</ElButton>
      </div>
    </template>

    <ListTable
      :key="tableKey"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="产品信息加载失败"
      :default-sort="defaultSort"
      @sort-change="handleSortChange"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn
        prop="product_number"
        label="品号"
        width="130"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        fixed="left"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="product_code"
        label="产品编码"
        width="130"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ row.product_code || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="类别" width="120" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.category_name || '—' }}
          <ElTooltip
            v-if="row.category_item_mismatch"
            :content="`历史货号属于“${row.item_category_name}”；主动修改后必须重新匹配。`"
          >
            <span class="text-warning" aria-label="历史类别货号不匹配">!</span>
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn
        prop="product_name"
        label="品名"
        min-width="200"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      />
      <ElTableColumn prop="specification" label="规格" min-width="160" show-overflow-tooltip />
      <ElTableColumn prop="unit_name" label="单位" width="72" show-overflow-tooltip />
      <ElTableColumn prop="item_number" label="货号" width="120" show-overflow-tooltip />
      <ElTableColumn label="仓库" width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.warehouse_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="规模" width="80">
        <template #default="{ row }">
          <StatusTag
            class="scale-tag"
            :tone="row.scale === 'CUSTOM' ? 'active' : 'neutral'"
            :label="row.scale === 'CUSTOM' ? '定制' : '常规'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <StatusTag
            class="status-tag"
            :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
            :label="row.status === 'ACTIVE' ? '正常' : '废弃'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="can('change')" label="操作" width="88" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.product_name}操作`"
            :actions="[{ key: 'edit', label: '编辑' }]"
            @select="openDialog(row.id)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong>{{ hasFilters ? '没有符合筛选条件的产品' : '暂无产品信息' }}</strong>
        <span class="text-secondary">{{ can('add') ? '可新建第一条产品资料。' : '请调整筛选条件后重试。' }}</span>
      </template>
    </ListTable>
    <ProductDialog v-model="dialogVisible" :record-id="editingId" @saved="handleSaved" />
  </ListPage>
</template>
