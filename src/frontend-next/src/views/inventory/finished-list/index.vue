<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import { ElMessage } from 'element-plus';
import { onPageReturn } from '@/composables/usePageActive';
import { formatDate, formatQuantity } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import WarehouseConfigurationDialogs from '@/components/inventory/WarehouseConfigurationDialogs.vue';
import { guideState } from '@/components/guide/guide-start';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { FinishedRecord } from '@/types/finishedReceipts';
import AssemblyFinishedReceiptDialog from '../AssemblyFinishedReceiptDialog.vue';
import AssemblyPlanPicker from '../AssemblyPlanPicker.vue';
import ReceiptBatchColors from '../ReceiptBatchColors.vue';
import InboundRecords from '../finished-inbound-records/index.vue';
import OffTaskDialog from './modules/off-task-dialog.vue';
import StockActions from './modules/stock-actions.vue';
import StockDetailDialog from './modules/stock-detail-dialog.vue';
import FinishedOverview from './overview/index.vue';
import { notCalculated, outboundQuery, stockProduct, stockQuantity } from './stock-display';
import type { StockRow } from './stock-display';
import { isPlacement, stockGuides } from './stock-guides';
import type { StockGuideValue } from './stock-guides';
import { useFinishedStock } from './use-finished-stock';

type StockTab = 'overview' | 'stock' | 'pending';
const tabs: Record<StockTab, string> = { overview: '概况', stock: '库存汇总', pending: '待确认入库' };
function readStockTab(value: unknown): StockTab {
  if (value === 'stock') return 'stock';
  if (value === 'pending') return 'pending';
  return 'overview';
}

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const canDirect = computed(
  () =>
    auth.user?.is_superuser === true ||
    (auth.hasPermission('inventory.direct_finishedgoodsreceipt') &&
      auth.hasPermission('inventory.confirm_finishedgoodsreceipt'))
);
const canInbound = computed(() => canDirect.value || auth.hasPermission('inventory.add_finishedgoodsreceipt'));
const canOutbound = computed(() => auth.hasPermission('inventory.add_finishedgoodsoutbound'));
const canConfigure = computed(
  () => auth.hasPermission('inventory.view_warehouse') || auth.hasPermission('inventory.view_warehouselocation')
);

const stock = useFinishedStock();
const { rows, total, page, pageSize, loading, error, draft, applied, selectedRows, options, zones, hasFilters } = stock;

const stockTab = ref(readStockTab(route.query.tab));
const overview = ref<InstanceType<typeof FinishedOverview>>();
const receiptRecords = ref<InstanceType<typeof InboundRecords>>();
const detailDialog = ref<InstanceType<typeof StockDetailDialog>>();
const warehouseConfiguration = ref<InstanceType<typeof WarehouseConfigurationDialogs>>();
const planPickerVisible = ref(false);
const offTaskDialog = ref<InstanceType<typeof OffTaskDialog>>();
const finishedReceiptPlanId = ref<string | null>(null);

function showTab(value: StockTab) {
  if (stockTab.value === value) return;
  stockTab.value = value;
  selectedRows.value = [];
  if (value === 'stock') stock.load();
}
function switchStockTab(value: StockTab) {
  if (stockTab.value === value) return;
  showTab(value);
  router.replace({ query: { ...route.query, tab: value } });
}
watch(
  () => route.query.tab,
  value => showTab(readStockTab(value))
);

function receiptSubmitted() {
  if (stockTab.value === 'pending') receiptRecords.value?.load();
  else if (stockTab.value === 'overview') overview.value?.refresh();
  else if (canDirect.value) stock.load();
}

function openOutbound(row?: StockRow) {
  if (!canOutbound.value || loading.value) return;
  const items = row ? [row] : selectedRows.value;
  if (!items.length) {
    ElMessage.warning('请先勾选需要出库的库存。');
    return;
  }
  if (new Set(items.map(item => item.production_task_id || item.task_number)).size !== 1) {
    ElMessage.warning('请只选择同一生产任务单或同一原单号的库存。');
    return;
  }
  const first = items[0]!;
  const query = first.production_task_id
    ? outboundQuery(first, applied.value)
    : { receipt_ids: items.flatMap(item => item.receipt_ids).join(',') };
  router.push({ name: 'finished-goods-outbound-new', query });
}

const guides = computed(() =>
  stockGuides({
    confirm: auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_finishedgoodsreceipt'),
    outbound: canOutbound.value
  })
);
async function startGuide(value: StockGuideValue, key: string) {
  if (!isPlacement(key)) {
    router.push({ name: 'finished-goods-outbound-new', query: value as LocationQueryRaw, state: guideState });
    return;
  }
  switchStockTab('pending');
  await nextTick();
  receiptRecords.value?.startGuide(value as FinishedRecord);
}

function rowActions(row: StockRow) {
  return [
    ...(canOutbound.value && (row.production_task_id || row.off_task) ? [{ key: 'outbound', label: '成品出库' }] : []),
    { key: 'detail', label: '库存详情' }
  ];
}
function select(row: StockRow, key: string) {
  if (key === 'outbound') openOutbound(row);
  else detailDialog.value?.open(row, applied.value);
}

/** 两栏各有自己的筛选选项，新增的仓库、库区要立刻能选到 */
function configurationSaved() {
  stock.loadOptions();
  receiptRecords.value?.loadOptions();
}

onPageReturn(() => {
  if (stockTab.value === 'stock') stock.load();
  else if (stockTab.value === 'pending') receiptRecords.value?.load();
  else overview.value?.refresh();
});
onMounted(() => {
  if (stockTab.value === 'stock') stock.load();
  stock.loadOptions();
});
</script>

<template>
  <div class="h-full min-h-0">
    <FinishedOverview v-if="stockTab === 'overview'" ref="overview">
      <template #actions>
        <StockActions
          :can-configure="canConfigure"
          :can-inbound="canInbound"
          :can-direct="canDirect"
          :guides="guides"
          @guide="startGuide"
          @configure="warehouseConfiguration?.open($event)"
          @inbound="planPickerVisible = true"
          @off-task="offTaskDialog?.open()"
        />
      </template>
      <template #tabs>
        <UnderlineTabs
          label="成品汇总视图"
          :items="tabs"
          :model-value="stockTab"
          @update:model-value="switchStockTab"
        />
      </template>
    </FinishedOverview>

    <InboundRecords v-else-if="stockTab === 'pending'" ref="receiptRecords" warehouse-status="PENDING">
      <template #actions>
        <StockActions
          :can-configure="canConfigure"
          :can-inbound="canInbound"
          :can-direct="canDirect"
          :guides="guides"
          @guide="startGuide"
          @configure="warehouseConfiguration?.open($event)"
          @inbound="planPickerVisible = true"
          @off-task="offTaskDialog?.open()"
        />
      </template>
      <template #tabs>
        <UnderlineTabs
          class="shrink-0 px-12px pb-8px"
          label="成品汇总视图"
          :items="tabs"
          :model-value="stockTab"
          @update:model-value="switchStockTab"
        />
      </template>
    </InboundRecords>

    <ListPage v-else title="成品汇总">
      <template #actions>
        <StockActions
          :can-configure="canConfigure"
          :can-inbound="canInbound"
          :can-direct="canDirect"
          :guides="guides"
          @guide="startGuide"
          @configure="warehouseConfiguration?.open($event)"
          @inbound="planPickerVisible = true"
          @off-task="offTaskDialog?.open()"
        />
      </template>

      <template #filters>
        <ListFilters label="筛选成品库存" @search="stock.search" @reset="stock.reset">
          <ListSearch
            v-model="draft.q"
            class="w-224px!"
            label="搜索生产任务单号、原单号、品号、品名、货号、规格或颜色"
            placeholder="任务单号、品名、货号、颜色"
            @search="stock.search"
          />
          <ElSelect
            v-model="draft.warehouse_id"
            clearable
            placeholder="全部仓库"
            aria-label="仓库"
            @change="stock.changeWarehouse"
          >
            <ElOption v-for="item in options.warehouses" :key="item.id" :value="item.id" :label="item.warehouse_name" />
          </ElSelect>
          <ElSelect v-model="draft.zone_id" clearable placeholder="全部库区" aria-label="库区" @change="stock.search">
            <ElOption v-for="item in zones" :key="item.id" :value="item.id" :label="item.zone_name" />
          </ElSelect>
        </ListFilters>
      </template>

      <div class="flex-y-center shrink-0 px-12px pb-8px">
        <UnderlineTabs
          label="成品汇总视图"
          :items="tabs"
          :model-value="stockTab"
          @update:model-value="switchStockTab"
        />
        <div v-if="canOutbound" class="ml-auto flex-y-center gap-12px">
          <span class="text-secondary">已选 {{ selectedRows.length }} 条</span>
          <ElButton :disabled="!selectedRows.length" @click="openOutbound()">批量出库</ElButton>
        </div>
      </div>
      <ListTable
        class="is-two-line"
        :rows="rows"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="error"
        error-title="成品库存加载失败"
        @retry="stock.load"
        @update:page="stock.changePage"
        @update:page-size="stock.changePageSize"
        @selection-change="selectedRows = $event"
      >
        <ElTableColumn v-if="canOutbound" type="selection" width="44" fixed="left" />
        <ElTableColumn label="任务单号 / 原单号" min-width="150" fixed="left" show-overflow-tooltip>
          <template #default="{ row }">{{ row.task_number || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="品名 / 规格" min-width="150">
          <template #default="{ row }">
            <div class="ellipsis-text" :title="row.product_name">{{ row.product_name || '—' }}</div>
            <div class="ellipsis-text text-12px text-secondary" :title="row.specification">
              {{ row.specification || '—' }}
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="颜色" min-width="112">
          <template #default="{ row }">
            <ReceiptBatchColors
              v-if="row.products?.length"
              :products="row.products.map(stockProduct)"
              quantity-label="当前库存"
            />
            <div v-else class="ellipsis-text" :title="row.actual_color">{{ row.actual_color || '—' }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="当前库存" min-width="110" align="right" show-overflow-tooltip>
          <template #default="{ row }">{{ stockQuantity(row) }}</template>
        </ElTableColumn>
        <ElTableColumn label="产品编码 / 货号" min-width="130">
          <template #default="{ row }">
            <div class="ellipsis-text" :title="row.product_code">{{ row.product_code || '—' }}</div>
            <div class="ellipsis-text text-12px text-secondary" :title="row.item_number">
              {{ row.item_number || '—' }}
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="类别" min-width="84" show-overflow-tooltip>
          <template #default="{ row }">{{ row.category || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="仓库 / 库区" min-width="120">
          <template #default="{ row }">
            <div class="ellipsis-text" :title="row.warehouse_name">{{ row.warehouse_name || '—' }}</div>
            <div class="ellipsis-text text-12px text-secondary" :title="row.zone_name">{{ row.zone_name || '—' }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="在库记录" min-width="80" align="right">
          <template #default="{ row }">{{ formatQuantity(row.batch_count) }}</template>
        </ElTableColumn>
        <ElTableColumn label="占用箱位" min-width="80" align="right">
          <template #default="{ row }">{{ notCalculated(row.occupied_box_slots) }}</template>
        </ElTableColumn>
        <ElTableColumn label="最近入库" min-width="104">
          <template #default="{ row }">{{ formatDate(row.latest_inbound_time) }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="172" fixed="right">
          <template #default="{ row }">
            <RowActions
              :label="`${row.task_number || row.product_name}操作`"
              :actions="rowActions(row)"
              @select="select(row, $event)"
            />
          </template>
        </ElTableColumn>
        <template #empty>
          <span>{{ hasFilters ? '没有符合当前条件的成品库存' : '暂无成品库存' }}</span>
          <ElButton v-if="hasFilters" @click="stock.reset">清除筛选</ElButton>
        </template>
      </ListTable>
    </ListPage>

    <AssemblyPlanPicker
      v-model="planPickerVisible"
      :warehouse-direct="canDirect"
      @select="finishedReceiptPlanId = $event"
    />
    <AssemblyFinishedReceiptDialog
      v-if="finishedReceiptPlanId"
      :key="`${finishedReceiptPlanId}:${canDirect}`"
      :schedule-product-id="finishedReceiptPlanId"
      warehouse-entry
      :warehouse-direct="canDirect"
      @submitted="receiptSubmitted"
      @closed="finishedReceiptPlanId = null"
    />
    <OffTaskDialog ref="offTaskDialog" @submitted="receiptSubmitted" />
    <StockDetailDialog ref="detailDialog" />
    <WarehouseConfigurationDialogs ref="warehouseConfiguration" warehouse-type="FINISHED" @saved="configurationSaved" />
  </div>
</template>
