<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchRawMaterialOptions, fetchRawMaterials } from '@/api/rawMaterials';
import { useListPage } from '@/hooks/use-list-page';
import { useTableOrder } from '@/hooks/use-table-order';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { RawMaterialInformation, RawMaterialItemType, RawMaterialOrdering } from '@/types/rawMaterial';
import { fieldErrorMessage } from '../shared/field-error';
import { useOptions } from '../shared/use-options';
import MaterialDialog from './modules/material-dialog.vue';
import { emptyMaterialOptions } from './use-material-form';

const auth = useAuthStore();
const can = (action: string) =>
  auth.user?.is_superuser === true || auth.hasPermission(`products.${action}_rawmaterialinformation`);
const canViewPage = computed(() => can('view'));

const newFilters = () => ({ q: '', item_type: '', category: '', warehouse: '' });
const list = useListPage<RawMaterialInformation, ReturnType<typeof newFilters>, RawMaterialOrdering>({
  filters: newFilters,
  ordering: 'material_name',
  fetch: ({ filters, page, pageSize, ordering }) =>
    fetchRawMaterials({
      page,
      page_size: pageSize,
      q: filters.q || undefined,
      item_type: filters.item_type as RawMaterialItemType | '',
      category_id: filters.category || undefined,
      warehouse_number: filters.warehouse || undefined,
      ordering
    }),
  errorMessage: error => fieldErrorMessage(error, '原料信息加载失败，请重试。')
});
const { rows, total, loading, error, draft, state, hasFilters } = list;
const { tableKey, defaultSort, handleSortChange, changeOrdering, reset } = useTableOrder(list);
const { options, optionsLoading, optionsError, loadOptions } = useOptions(
  emptyMaterialOptions(),
  fetchRawMaterialOptions,
  '筛选选项加载失败，原料列表仍可使用。'
);
const filterCategories = computed(() =>
  options.value.categories.filter(item => !draft.item_type || item.item_type === draft.item_type)
);

const selectedCount = ref(0);
const dialogVisible = ref(false);
const editingId = ref<string>();
const reloadAll = () => Promise.all([loadOptions(), list.load()]);

function changeItemType() {
  if (!filterCategories.value.some(item => item.id === draft.category)) draft.category = '';
}

function openDialog(id?: string) {
  editingId.value = id;
  dialogVisible.value = true;
}

async function handleSaved() {
  await list.load();
  if (error.value) ElMessage.warning('原料已保存，但列表刷新失败；请点击刷新查看最新结果。');
}

const colorText = (row: RawMaterialInformation) =>
  !row.color_name || row.color_name === '/' ? '无颜色（/）' : row.color_name;
const isPackaging = (row: RawMaterialInformation) => row.item_type === 'MATERIAL' && row.category_name === '包材';

function auxiliaryText(row: RawMaterialInformation) {
  if (!isPackaging(row)) return '—';
  return row.is_packaging_auxiliary ? '是' : '否';
}

function boxShapeText(row: RawMaterialInformation) {
  const shape = options.value.box_shapes.find(item => item.value === row.box_shape);
  return (isPackaging(row) && shape?.label) || '—';
}

// 换了一批数据，表格会清掉勾选
watch(rows, () => {
  selectedCount.value = 0;
});
onMounted(() => {
  if (canViewPage.value) reloadAll();
});
</script>

<template>
  <div v-if="!canViewPage" class="flex-col-center gap-8px p-48px" data-testid="raw-material-no-permission">
    <h1 class="text-16px font-600">无权查看原料信息</h1>
    <p class="text-secondary">请联系管理员开通“原料信息查看”权限后重试。</p>
  </div>
  <ListPage v-else title="原料信息" data-testid="raw-material-information-page">
    <template #filters>
      <ListFilters label="原料筛选" @search="list.search" @reset="reset">
        <ListSearch
          v-model="draft.q"
          label="搜索品名、规格、颜色"
          placeholder="搜索品名、规格、颜色"
          @search="list.search"
        />
        <ElSelect
          v-model="draft.item_type"
          aria-label="类型"
          placeholder="类型：全部"
          clearable
          @change="changeItemType"
        >
          <ElOption v-for="item in options.item_types" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect
          v-model="draft.category"
          aria-label="类别"
          placeholder="类别：全部"
          clearable
          filterable
          :loading="optionsLoading"
        >
          <ElOption v-for="item in filterCategories" :key="item.id" :label="item.category_name" :value="item.id" />
        </ElSelect>
        <ElSelect
          v-model="draft.warehouse"
          aria-label="仓库"
          placeholder="仓库：全部"
          clearable
          filterable
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in options.warehouses"
            :key="`${item.warehouse_number}:${item.warehouse_name}`"
            :label="item.warehouse_name"
            :value="item.warehouse_number"
          />
        </ElSelect>
      </ListFilters>
    </template>
    <template #actions>
      <span class="self-center text-secondary">已选 {{ selectedCount }} 项</span>
      <ElSelect
        class="w-160px!"
        :model-value="state.ordering"
        aria-label="原料排序"
        @update:model-value="changeOrdering"
      >
        <ElOption label="排序：品名升序" value="material_name" />
        <ElOption label="排序：品名降序" value="-material_name" />
        <ElOption label="排序：最近更新" value="-updated_at" />
        <ElOption label="排序：最早更新" value="updated_at" />
      </ElSelect>
      <ElButton :loading="loading" @click="reloadAll">刷新</ElButton>
      <ElButton v-if="can('add')" class="ml-0!" type="primary" data-action="create" @click="openDialog()">
        新增原料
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
      error-title="原料信息加载失败"
      :default-sort="defaultSort"
      @selection-change="selectedCount = $event.length"
      @sort-change="handleSortChange"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn type="selection" width="44" fixed="left" />
      <ElTableColumn
        prop="material_name"
        label="品名"
        min-width="180"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        fixed="left"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="color_name"
        label="颜色"
        width="112"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ colorText(row) }}</template>
      </ElTableColumn>
      <ElTableColumn
        prop="specification"
        label="规格"
        min-width="180"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="item_type"
        label="类型"
        width="92"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
      >
        <template #default="{ row }">
          <StatusTag :tone="row.item_type === 'MATERIAL' ? 'neutral' : 'active'" :label="row.item_type_label" />
        </template>
      </ElTableColumn>
      <ElTableColumn
        prop="category_name"
        label="类别"
        width="108"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="unit_name"
        label="单位"
        width="84"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="warehouse"
        label="仓库"
        width="120"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ row.warehouse_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn
        prop="is_packaging_auxiliary"
        label="包材辅料"
        width="108"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
      >
        <template #default="{ row }">{{ auxiliaryText(row) }}</template>
      </ElTableColumn>
      <ElTableColumn
        prop="box_shape"
        label="箱子形状"
        width="108"
        sortable="custom"
        :sort-orders="['ascending', 'descending']"
      >
        <template #default="{ row }">{{ boxShapeText(row) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="can('change')" label="操作" width="88" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.material_name}操作`"
            :actions="[{ key: 'edit', label: '编辑' }]"
            @select="openDialog(row.id)"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong>{{ hasFilters ? '没有符合筛选条件的原料' : '暂无原料信息' }}</strong>
        <span class="text-secondary">{{ can('add') ? '可新建第一条原料资料。' : '请调整筛选条件后重试。' }}</span>
      </template>
    </ListTable>
    <MaterialDialog v-model="dialogVisible" :record-id="editingId" @saved="handleSaved" />
  </ListPage>
</template>
