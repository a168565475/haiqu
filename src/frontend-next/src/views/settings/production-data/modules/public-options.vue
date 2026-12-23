<script setup lang="ts">
import { computed } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PublicMaterialRecord } from '@/types/materialCatalog';
import { isSpecificationSource, recordEditable, usePublicOptions } from '../use-public-options';
import type { OptionPlace } from '../use-public-options';
import PublicOptionDialog from './public-option-dialog.vue';

const props = defineProps<OptionPlace>();
const emit = defineEmits<{ openExisting: [resource: string] }>();

const options = usePublicOptions(props);
const {
  canView,
  canMaintain,
  canChangeStatus,
  metadataLoading,
  metadataError,
  field,
  resource,
  isDimension,
  isAggregatedWeight,
  records,
  loading,
  loadError,
  keyword,
  statusFilter,
  page,
  pageSize,
  total,
  opening,
  locked,
  canClose,
  loadMetadata,
  loadRecords,
  search,
  resetFilters,
  changePage,
  changePageSize,
  openCreate,
  openEdit,
  changeStatus
} = options;

const hint = computed(() => {
  if (isDimension.value) return '将已有规格关联到形状，选料时按形状显示规格。';
  return isAggregatedWeight.value
    ? '克重合并已有辅料规格和公共配置；来源规格项只读，请在本组规格中修改。'
    : '此处维护公共选项，供原料属性和选料时使用。';
});
const emptyText = computed(() => {
  if (!field.value) return '当前属性配置不存在，请刷新生产维护';
  return resource.value ? '当前账号没有公共原料属性的查看权限' : '当前属性由已有维护表管理';
});

type ActionKey = 'source' | 'edit' | 'status';

function actionsOf(row: PublicMaterialRecord) {
  const disabled = locked.value;
  if (isSpecificationSource(row)) return [{ key: 'source' as ActionKey, label: '维护来源规格', disabled }];
  if (!recordEditable(row)) return [];
  const status = row.status === 'ACTIVE' ? '停用' : '启用';
  return [
    ...(canMaintain.value ? [{ key: 'edit' as ActionKey, label: '编辑', disabled }] : []),
    ...(canChangeStatus.value ? [{ key: 'status' as ActionKey, label: status, disabled }] : [])
  ];
}

function handleAction(key: ActionKey, row: PublicMaterialRecord) {
  if (key === 'edit') openEdit(row);
  else if (key === 'status') changeStatus(row);
  else if (canClose()) emit('openExisting', 'accessory-specifications');
}

useUnsavedChanges(() => locked.value);
defineExpose({ canClose });
</script>

<template>
  <div v-loading="metadataLoading" class="h-full min-h-0" data-testid="public-material-options-settings">
    <div v-if="metadataError" class="flex-col-center gap-12px p-48px" role="alert">
      <p>{{ metadataError }}</p>
      <ElButton type="primary" @click="loadMetadata">重新加载</ElButton>
    </div>
    <ListPage v-else-if="field && resource && canView" :title="field.label">
      <template #filters>
        <ListFilters label="筛选公共选项" @search="search" @reset="resetFilters">
          <ListSearch v-model="keyword" label="搜索当前属性" placeholder="搜索当前属性" @search="search" />
          <ElSelect v-model="statusFilter" aria-label="状态" placeholder="状态：全部" clearable>
            <ElOption label="启用" value="ACTIVE" />
            <ElOption label="停用" value="INACTIVE" />
          </ElSelect>
        </ListFilters>
      </template>
      <template #actions>
        <ElButton :disabled="locked" @click="loadRecords">刷新</ElButton>
        <ElButton
          v-if="canMaintain"
          class="ml-0!"
          type="primary"
          :loading="opening"
          :disabled="locked"
          @click="openCreate"
        >
          新增{{ isDimension ? '形状规格' : field.label }}
        </ElButton>
      </template>
      <template #notice>
        <p class="text-secondary">{{ hint }}</p>
      </template>
      <ListTable
        :rows="records"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="loadError"
        error-title="公共选项加载失败"
        @retry="loadRecords"
        @update:page="changePage"
        @update:page-size="changePageSize"
      >
        <ElTableColumn v-if="isDimension" key="shape" prop="shape_name" label="形状" min-width="130" />
        <ElTableColumn v-if="isDimension" key="diameter" prop="diameter_value" label="规格" min-width="160" />
        <ElTableColumn v-else key="value" prop="value" :label="field.label" min-width="180" show-overflow-tooltip />
        <ElTableColumn v-if="isAggregatedWeight" key="source" label="来源" width="110">
          <template #default="{ row }">{{ isSpecificationSource(row) ? '辅料规格' : '公共配置' }}</template>
        </ElTableColumn>
        <ElTableColumn v-if="isAggregatedWeight" key="count" label="使用规格数" width="110">
          <template #default="{ row }">{{ row.source_count ?? 0 }}</template>
        </ElTableColumn>
        <ElTableColumn key="status" label="状态" width="90">
          <template #default="{ row }">
            <StatusTag
              :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
              :label="row.status === 'ACTIVE' ? '启用' : '停用'"
            />
          </template>
        </ElTableColumn>
        <ElTableColumn key="sort" prop="sort_order" label="排序" width="82" />
        <ElTableColumn key="description" label="说明" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">{{ row.description || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn
          v-if="canMaintain || canChangeStatus || isAggregatedWeight"
          key="actions"
          label="操作"
          width="140"
          fixed="right"
        >
          <template #default="{ row }">
            <RowActions label="公共选项操作" :actions="actionsOf(row)" @select="handleAction($event, row)" />
          </template>
        </ElTableColumn>
        <template #empty><span class="text-secondary">暂无公共选项</span></template>
      </ListTable>
    </ListPage>
    <p v-else-if="!metadataLoading" class="p-48px text-center text-secondary">{{ emptyText }}</p>
    <PublicOptionDialog :options="options" />
  </div>
</template>
