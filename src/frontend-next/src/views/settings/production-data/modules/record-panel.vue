<script setup lang="ts">
import { computed } from 'vue';
import { useProtectedResourceUrls } from '@/composables/useProtectedResourceUrl';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { ProductColor, ProductionDataRecord } from '@/types/productionData';
import type { CategoryDefinition } from '../production-groups';
import { itemTypeOptions, recordCategories } from '../record-fields';
import type { ProductionRecords } from '../use-production-records';

const props = defineProps<{ category: CategoryDefinition; list: ProductionRecords }>();
const emit = defineEmits<{ create: []; edit: [row: ProductionDataRecord] }>();
const { records, loading, loadError, filters, page, pageSize, total } = props.list;
const { productCategories, accessoryProductNames, canAddSelected, canChangeSelected, canChangeStatus } = props.list;
const { loadRecords, reloadAll, runSearch, resetFilters, changePage, changePageSize, changeStatus } = props.list;

const columns = computed(() => recordCategories[props.category.key].columns);
const productNameKind = computed(() => {
  if (props.category.key === 'accessory-specification') return '规格';
  return props.category.key === 'accessory-color' ? '颜色' : '';
});
const imageResources = useProtectedResourceUrls(() =>
  props.category.key === 'color' ? records.value.map(record => (record as ProductColor).image_url) : []
);

function actionsOf(row: ProductionDataRecord) {
  return [
    ...(canChangeSelected.value ? [{ key: 'edit' as const, label: '编辑' }] : []),
    ...(canChangeStatus(row) ? [{ key: 'status' as const, label: row.status === 'ACTIVE' ? '停用' : '启用' }] : [])
  ];
}

function handleAction(key: 'edit' | 'status', row: ProductionDataRecord) {
  if (key === 'edit') emit('edit', row);
  else changeStatus(row);
}
</script>

<template>
  <ListPage :title="category.label">
    <template #filters>
      <ListFilters label="筛选资料" @search="runSearch" @reset="resetFilters">
        <ListSearch v-model="filters.keyword" label="搜索当前资料" placeholder="搜索当前资料" @search="runSearch" />
        <ElSelect v-model="filters.status" aria-label="状态" placeholder="状态：全部" clearable>
          <ElOption label="启用" value="ACTIVE" />
          <ElOption label="停用" value="INACTIVE" />
        </ElSelect>
        <ElSelect
          v-if="category.key === 'category'"
          v-model="filters.itemType"
          aria-label="品号类型"
          placeholder="品号类型：全部"
          clearable
        >
          <ElOption v-for="item in itemTypeOptions" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElSelect
          v-if="category.key === 'item'"
          v-model="filters.category"
          aria-label="产品类别"
          placeholder="产品类别：全部"
          clearable
          filterable
        >
          <ElOption v-for="item in productCategories" :key="item.id" :label="item.category_name" :value="item.id" />
        </ElSelect>
        <ElSelect
          v-if="productNameKind"
          v-model="filters.productName"
          :aria-label="`${productNameKind}所属品名`"
          :placeholder="`${productNameKind}所属品名：全部`"
          clearable
          filterable
        >
          <ElOption v-for="item in accessoryProductNames" :key="item.id" :label="item.product_name" :value="item.id" />
        </ElSelect>
        <ElSelect
          v-if="category.key === 'color'"
          v-model="filters.image"
          aria-label="图片状态"
          placeholder="图片：全部"
          clearable
        >
          <ElOption label="已有图片" value="true" />
          <ElOption label="暂无图片" value="false" />
        </ElSelect>
      </ListFilters>
    </template>
    <template #actions>
      <ElButton @click="reloadAll">刷新</ElButton>
      <ElButton v-if="canAddSelected" class="ml-0!" type="primary" @click="emit('create')">
        新增{{ category.title }}
      </ElButton>
    </template>
    <ListTable
      :rows="records"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :loading="loading"
      :error="loadError"
      error-title="生产资料加载失败"
      @retry="loadRecords"
      @update:page="changePage"
      @update:page-size="changePageSize"
    >
      <ElTableColumn
        v-for="column in columns"
        :key="`${category.key}:${column.key}`"
        :label="column.label"
        :width="column.width"
        :min-width="column.minWidth"
        show-overflow-tooltip
      >
        <template #default="{ row }">
          <template v-if="column.key === 'image_url'">
            <ElImage
              v-if="row.image_url && imageResources.active.value"
              class="color-thumb h-32px w-32px rounded-4px"
              :src="imageResources.urlFor(row.image_url)"
              :preview-src-list="imageResources.urlsFor([row.image_url])"
              preview-teleported
              fit="cover"
            />
            <span v-else class="text-secondary">暂无</span>
          </template>
          <template v-else-if="column.key === 'inventory_raw_material'">
            <span v-if="row.inventory_raw_material">
              {{ row.inventory_material_name }}（{{ row.inventory_material_unit }}）
            </span>
            <span v-else class="text-warning">未关联，领料时将阻断</span>
          </template>
          <template v-else>{{ row[column.key] ?? '—' }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="90">
        <template #default="{ row }">
          <StatusTag
            :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
            :label="row.status === 'ACTIVE' ? '启用' : '停用'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="sort_order" label="排序" width="82" />
      <ElTableColumn label="操作" width="140" fixed="right">
        <template #default="{ row }">
          <RowActions label="资料操作" :actions="actionsOf(row)" @select="handleAction($event, row)" />
        </template>
      </ElTableColumn>
      <template #empty><span class="text-secondary">暂无生产资料</span></template>
    </ListTable>
  </ListPage>
</template>
