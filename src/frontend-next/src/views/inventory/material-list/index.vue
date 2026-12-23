<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { ArrowDown } from '@element-plus/icons-vue';
import { formatDate, formatQuantity } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import WarehouseConfigurationDialogs from '@/components/inventory/WarehouseConfigurationDialogs.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import { useMaterialStock } from './use-material-stock';
import type { StockRow } from './use-material-stock';

const auth = useAuthStore();
const router = useRouter();
const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
const canView = computed(() => can('inventory.view_materialinbound'));
const canConfigure = computed(() => can('inventory.view_warehouse') || can('inventory.view_warehousezone'));

const list = useMaterialStock();
const {
  rows,
  total,
  loading,
  error,
  draft,
  state,
  hasFilters,
  options,
  stockKind,
  bomSections,
  activeSection,
  attributeFields,
  warehousesForFilter,
  zonesForFilter,
  search,
  reset,
  selectSection,
  changeWarehouse,
  changeStockKind,
  loadOptions
} = list;

const semi = computed(() => stockKind.value === 'SEMI');
const showCoatingFilter = computed(() => semi.value && activeSection.value === 'TUBE');
const showWeight = computed(() => !semi.value && activeSection.value === 'HARDWARE');
/** 旧库存模式下半成品按生产单分开存放，公共库存没有这两项 */
const showTask = computed(() => semi.value && options.value.stock_mode !== 'PUBLIC_V2');
const showTrace = computed(() => !semi.value || rows.value.some(row => Boolean(row.material_catalog_id)));
const sectionTabs = computed(() => Object.fromEntries(bomSections.value.map(item => [item.key, item.label])));

function attributeText(row: StockRow, key: string) {
  const value = row.inventory_attributes?.[key];
  return value === undefined || value === null || value === '' ? '—' : value;
}

function stockWeightText(row: StockRow) {
  const weight = row.weight_quantity_kg ?? row.weight_quantity;
  if (weight !== undefined && weight !== null && /^\d+(?:\.\d+)?$/.test(String(weight))) return formatQuantity(weight);
  return row.measurement_kind === 'HARDWARE_WEIGHT' ? '重量待核对' : '—';
}

function rowActions(row: StockRow) {
  if (!semi.value) {
    return [
      { key: 'purchases' as const, label: '采购' },
      { key: 'issues' as const, label: '领用' }
    ];
  }
  return row.material_catalog_id ? [{ key: 'purchases' as const, label: '查看' }] : [];
}

function openMaterialDetail(row: StockRow, tab: 'issues' | 'purchases' = 'issues') {
  if (!row.stock_item_id) {
    ElMessage.warning('该库存行缺少稳定原料标识，暂不能查看订单追溯。');
    return;
  }
  router.push({
    name: 'material-inventory-detail',
    params: { stockItemId: row.stock_item_id },
    query: { tab, ...(row.material_catalog_id ? { identity_key: row.identity_key } : {}) }
  });
}

const warehouseConfiguration = ref<InstanceType<typeof WarehouseConfigurationDialogs>>();
function openConfig(kind: 'warehouse' | 'location') {
  warehouseConfiguration.value?.open(kind);
}

onMounted(() => {
  if (!canView.value) return;
  list.load();
  loadOptions();
});
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-8px">
    <h1 class="text-16px font-600">无权查看材料库存</h1>
    <p class="text-secondary">请联系管理员开通材料库存查看权限。</p>
  </section>
  <ListPage v-else title="材料汇总" data-testid="material-inventory-page">
    <template #actions>
      <ElDropdown v-if="canConfigure" trigger="click" @command="openConfig">
        <ElButton>
          配置
          <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
        </ElButton>
        <template #dropdown>
          <ElDropdownMenu>
            <ElDropdownItem command="warehouse">仓库信息</ElDropdownItem>
            <ElDropdownItem command="location">库区设置</ElDropdownItem>
          </ElDropdownMenu>
        </template>
      </ElDropdown>
    </template>

    <template #filters>
      <ListFilters label="材料库存筛选" @search="search" @reset="reset">
        <ElRadioGroup
          :model-value="stockKind"
          aria-label="库存性质"
          @update:model-value="changeStockKind($event === 'SEMI' ? 'SEMI' : 'RAW')"
        >
          <ElRadioButton value="RAW">原材料</ElRadioButton>
          <ElRadioButton value="SEMI">半成品</ElRadioButton>
        </ElRadioGroup>
        <ListSearch
          v-model="draft.q"
          class="w-224px!"
          label="搜索原料名称、规格、拼音或首字母"
          placeholder="名称、规格、拼音或首字母"
          @search="search"
        />
        <ElSelect
          v-if="showCoatingFilter"
          v-model="draft.processing_status"
          class="coating-filter"
          clearable
          aria-label="喷塑状态"
          placeholder="喷塑状态：全部"
          @change="search"
        >
          <ElOption value="METAL" label="未喷塑" />
          <ElOption value="POWDER_COATING" label="已喷塑" />
        </ElSelect>
        <ElSelect
          v-model="draft.warehouse_id"
          clearable
          aria-label="材料仓"
          placeholder="材料仓：全部"
          @change="changeWarehouse"
        >
          <ElOption v-for="item in warehousesForFilter" :key="item.id" :value="item.id" :label="item.warehouse_name" />
        </ElSelect>
        <ElSelect v-model="draft.zone_id" clearable aria-label="库区" placeholder="库区：全部" @change="search">
          <ElOption v-for="item in zonesForFilter" :key="item.id" :value="item.id" :label="item.zone_name" />
        </ElSelect>
      </ListFilters>
    </template>

    <UnderlineTabs
      v-if="bomSections.length"
      class="shrink-0 px-12px pb-8px"
      label="材料分区"
      :items="sectionTabs"
      :model-value="activeSection"
      @update:model-value="selectSection"
    />

    <ListTable
      :key="`${stockKind}-${activeSection}`"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="材料库存加载失败"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="材料名称" min-width="140" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-500">{{ row.part_name || '—' }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn
        v-for="field in attributeFields"
        :key="field.key"
        :label="field.label"
        :min-width="Math.max(88, field.label.length * 13 + 24)"
        show-overflow-tooltip
      >
        <template #default="{ row }">{{ attributeText(row, field.key) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="semi" label="加工状态" min-width="104" show-overflow-tooltip>
        <template #default="{ row }">{{ row.processing_status_label || row.completed_craft || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="当前库存" min-width="112" align="right">
        <template #default="{ row }">
          <strong class="font-600">{{ formatQuantity(row.inventory_quantity) }}</strong>
          {{ row.unit }}
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="showWeight" label="重量（kg）" min-width="104" align="right">
        <template #default="{ row }">{{ stockWeightText(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="材料仓" min-width="128" show-overflow-tooltip>
        <template #default="{ row }">{{ row.warehouse_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="库区" min-width="128" show-overflow-tooltip>
        <template #default="{ row }">{{ row.zone_name || '—' }}</template>
      </ElTableColumn>
      <template v-if="showTask">
        <ElTableColumn label="生产单号" min-width="136" show-overflow-tooltip>
          <template #default="{ row }">{{ row.production_task_number || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="产品" min-width="136" show-overflow-tooltip>
          <template #default="{ row }">{{ row.product_name || '—' }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="最近入库" width="108">
        <template #default="{ row }">{{ formatDate(row.latest_inbound_date) }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="showTrace" :label="semi ? '库存详情' : '订单追溯'" :width="semi ? 92 : 128" fixed="right">
        <template #default="{ row }">
          <RowActions label="库存详情" :actions="rowActions(row)" @select="openMaterialDetail(row, $event)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的库存' : '当前分区暂无库存' }}</span>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <WarehouseConfigurationDialogs ref="warehouseConfiguration" warehouse-type="MATERIAL" @saved="loadOptions" />
  </ListPage>
</template>
