<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue';
import { formatDate } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { FinishedRecord } from '@/types/finishedReceipts';
import {
  batchProduct,
  locationText,
  quantity,
  receiptNumbers,
  statusTag,
  warehouseText
} from '@/views/workshop/finished-receipts/finished-display';
import RecordDialog from '@/views/workshop/finished-receipts/modules/record-dialog.vue';
import { useFinishedDetail } from '@/views/workshop/finished-receipts/use-finished-detail';
import ReceiptBatchColors from '../ReceiptBatchColors.vue';
import PlacementDialog from './modules/placement-dialog.vue';
import { useInboundRecords } from './use-inbound-records';
import type { WarehouseStatus } from './use-inbound-records';
import { usePlacement } from './use-placement';

/** 点了引导才加载 */
const PlacementGuide = defineAsyncComponent(() => import('./placement-guide.vue'));

/** 成品入库记录（已入库），也作为成品汇总里“待确认入库”一栏（待入库） */
const props = defineProps<{ warehouseStatus: WarehouseStatus }>();
defineSlots<{ actions?: () => unknown; tabs?: () => unknown }>();

const auth = useAuthStore();
const pending = computed(() => props.warehouseStatus === 'PENDING');
const canConfirm = computed(
  () =>
    pending.value && (auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_finishedgoodsreceipt'))
);

const list = useInboundRecords(props.warehouseStatus);
const { rows, total, loading, error, draft, state, hasFilters, options, optionsError, zones, load, search } = list;
const { visible, detail, detailLoading, detailError, show, closeAll } = useFinishedDetail();

const placementState = usePlacement({
  canConfirm: () => canConfirm.value,
  readOnly: () => !pending.value,
  list,
  closeDetail(id) {
    if (detail.value?.id === id) closeAll();
  }
});
const { placementVisible, confirming, deleting, actionError, openPlacement, remove } = placementState;

const guiding = ref(false);
function startGuide(row: FinishedRecord) {
  guiding.value = true;
  openPlacement(row);
}
// 引导只管这一次打开的窗口
watch(placementVisible, shown => {
  if (!shown) guiding.value = false;
});

const batchProducts = (row: FinishedRecord) => (row.batch_items ?? []).map(batchProduct);

/** 已入库的一般只有“查看”，不在任务单里的还能删除 */
const actionWidth = computed(() => {
  if (pending.value) return 164;
  return rows.value.some(row => row.can_delete) ? 140 : 84;
});

/** 待入库单把“确认入库”放在外面，其余收进菜单 */
function rowActions(row: FinishedRecord) {
  const waiting = pending.value && row.status === 'PENDING';
  const disabled = Boolean(confirming.value || deleting.value);
  return [
    ...(waiting && row.source_type === 'ASSEMBLY' && canConfirm.value
      ? [{ key: 'confirm', label: '确认入库', disabled }]
      : []),
    { key: 'view', label: '查看' },
    ...((waiting || row.source_type === 'OFF_TASK') && row.can_delete
      ? [{ key: 'delete', label: '删除', danger: true, divided: true, disabled }]
      : [])
  ];
}

function select(row: FinishedRecord, key: string) {
  if (key === 'confirm') openPlacement(row);
  else if (key === 'delete') remove(row);
  else if (row.batch_items?.length) openPlacement(row, true);
  else show(row.id);
}

// 换了计划或任务就是另一批单据，正在看的弹窗要关掉
watch(list.scope, () => {
  closeAll();
  placementVisible.value = false;
});
onMounted(() => {
  load();
  list.loadOptions();
});
defineExpose({ load, loadOptions: list.loadOptions, startGuide });
</script>

<template>
  <ListPage :title="pending ? '成品汇总' : '成品入库记录'">
    <template #actions><slot name="actions" /></template>

    <template v-if="list.scoped.value || actionError || optionsError" #notice>
      <div v-if="list.scoped.value" class="flex-y-center gap-12px">
        <span>当前只显示所选生产任务或装配计划的入库记录</span>
        <ElButton link type="primary" @click="list.clearPlan">查看全部</ElButton>
      </div>
      <ElAlert v-if="actionError" :title="actionError" type="error" show-icon @close="actionError = ''" />
      <ElAlert v-if="optionsError" :title="optionsError" type="error" :closable="false" show-icon>
        <ElButton link type="primary" @click="list.loadOptions">重新读取仓库和库区</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <ListFilters label="筛选成品入库记录" @search="search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          class="w-224px!"
          label="搜索入库单号、生产单号、品号或品名"
          placeholder="单号、品号或品名"
          @search="search"
        />
        <ElSelect
          v-model="draft.warehouse_id"
          clearable
          placeholder="全部仓库"
          aria-label="仓库"
          @change="list.changeWarehouse"
        >
          <ElOption v-for="item in options.warehouses" :key="item.id" :value="item.id" :label="item.warehouse_name" />
        </ElSelect>
        <ElSelect v-model="draft.zone_id" clearable placeholder="全部库区" aria-label="库区" @change="search">
          <ElOption v-for="item in zones" :key="item.id" :value="item.id" :label="item.zone_name" />
        </ElSelect>
        <ElSelect v-model="draft.source" clearable placeholder="全部来源" aria-label="入库来源" @change="search">
          <ElOption label="装配入库" value="ASSEMBLY" />
          <ElOption v-if="!pending" label="仓库直入" value="WAREHOUSE_DIRECT" />
          <ElOption label="生产入库" value="PRODUCTION_ORDER" />
          <ElOption v-if="!pending" label="不在任务单里" value="OFF_TASK" />
        </ElSelect>
      </ListFilters>
    </template>

    <slot name="tabs" />
    <ListTable
      class="is-two-line"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      error-title="成品入库记录加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="任务单号 / 入库单号" min-width="158" fixed="left">
        <template #default="{ row }">
          <strong class="block ellipsis-text font-500" :title="row.task_number_snapshot">
            {{ row.task_number_snapshot || '—' }}
          </strong>
          <div class="ellipsis-text text-12px text-secondary" :title="receiptNumbers(row)">
            {{ row.receipt_number }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="品名 / 规格" min-width="150">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_name_snapshot">{{ row.product_name_snapshot }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.specification_snapshot">
            {{ row.specification_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="112">
        <template #default="{ row }">
          <ReceiptBatchColors v-if="row.batch_items?.length" :products="batchProducts(row)" />
          <div v-else class="ellipsis-text" :title="row.actual_color">{{ row.actual_color || '—' }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品编码 / 货号" min-width="130">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_code_snapshot">{{ row.product_code_snapshot || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.item_number_snapshot">
            {{ row.item_number_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="source_type_display" label="入库来源" min-width="92" show-overflow-tooltip />
      <ElTableColumn label="入库数量" min-width="110" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ quantity(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="仓库 / 库位" min-width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="warehouseText(row)">{{ warehouseText(row) }}</div>
          <div class="ellipsis-text text-12px text-secondary">{{ locationText(row) }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="入库日期" min-width="104">
        <template #default="{ row }">{{ formatDate(row.receipt_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="86">
        <template #default="{ row }"><StatusTag v-bind="statusTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" :width="actionWidth" fixed="right">
        <template #default="{ row }">
          <RowActions :label="`${row.receipt_number}操作`" :actions="rowActions(row)" @select="select(row, $event)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的入库记录' : '暂无入库记录' }}</span>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <PlacementGuide v-if="guiding" :state="placementState" @pick="startGuide" @close="guiding = false" />
    <PlacementDialog :state="placementState" :read-only="!pending" :can-confirm="canConfirm" @show="show" />
    <RecordDialog v-model="visible" :detail="detail" :loading="detailLoading" :error="detailError" />
  </ListPage>
</template>
