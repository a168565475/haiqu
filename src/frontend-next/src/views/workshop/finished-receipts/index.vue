<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { deleteAssemblyReceiptRecord } from '@/api/finishedReceipts';
import { formatDate } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import ReceiptBatchColors from '@/views/inventory/ReceiptBatchColors.vue';
import type { FinishedRecord } from '@/types/finishedReceipts';
import GuideEntry from '../guide/guide-entry.vue';
import { usePlanAccess } from '../plan-list/use-plan-access';
import { useReceiptRemoval } from '../receipt-removal/use-receipt-removal';
import { batchProduct, locationText, quantity, receiptNumbers, statusTag, warehouseText } from './finished-display';
import BatchDialog from './modules/batch-dialog.vue';
import RecordDialog from './modules/record-dialog.vue';
import { useFinishedDetail } from './use-finished-detail';
import { recordErrorMessage, useFinishedRecords } from './use-finished-records';

/** 车间查看自己交的货；仓库还没收的，填错了可以删掉重填 */
const { canReceiveFinished, canDeleteFinished } = usePlanAccess();
const detailState = useFinishedDetail();
const { visible, detail, detailLoading, detailError, batchVisible, batchTarget, show, open, closeAll } = detailState;
const list = useFinishedRecords(closeAll);
const { rows, total, loading, error, draft, state, hasFilters, scoped, load, search, reset, clearPlan } = list;

const { removing, removedCount, remove } = useReceiptRemoval({
  request: deleteAssemblyReceiptRecord,
  errorMessage: recordErrorMessage,
  refresh: () => {
    closeAll();
    return load();
  }
});
const openedReceipts = computed(() => {
  if (visible.value) return detail.value ? [detail.value] : [];
  return batchVisible.value ? (batchTarget.value?.batch_items ?? []) : [];
});

/** 点了引导才加载 */
const RemoveGuide = defineAsyncComponent(() => import('../receipt-removal/remove-guide.vue'));
const removeGuiding = ref(false);
const extraGuides = computed(() =>
  canDeleteFinished.value ? [{ key: 'finished-remove', title: '教我删填错的入库' }] : []
);

const batchProducts = (row: FinishedRecord) => (row.batch_items ?? []).map(batchProduct);

onMounted(load);
</script>

<template>
  <ListPage title="成品入库记录">
    <template #actions>
      <GuideEntry
        :topics="canReceiveFinished ? ['finished'] : []"
        :extras="extraGuides"
        @extra="removeGuiding = true"
      />
    </template>

    <template v-if="scoped" #notice>
      <div class="flex-y-center shrink-0 gap-12px text-secondary" role="status">
        只显示所选计划或任务的入库记录
        <ElButton link type="primary" @click="clearPlan">查看全部</ElButton>
      </div>
    </template>

    <template #filters>
      <ListFilters label="筛选成品入库记录" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.q"
          class="w-224px!"
          label="搜索入库单号、生产单号、品号或品名"
          placeholder="单号、品号或品名"
          @search="search"
        />
      </ListFilters>
    </template>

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
      <ElTableColumn label="品名 / 规格" min-width="156">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_name_snapshot">{{ row.product_name_snapshot || '—' }}</div>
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
      <ElTableColumn label="货号 / 产品编码" min-width="126">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.item_number_snapshot">{{ row.item_number_snapshot || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.product_code_snapshot">
            {{ row.product_code_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="入库数量" min-width="104" align="right">
        <template #default="{ row }">{{ quantity(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="仓库 / 库位" min-width="136">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="warehouseText(row)">{{ warehouseText(row) }}</div>
          <div class="ellipsis-text text-12px text-secondary">{{ locationText(row) }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="source_type_display" label="入库来源" min-width="92" show-overflow-tooltip />
      <ElTableColumn label="入库日期" width="108">
        <template #default="{ row }">{{ formatDate(row.receipt_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="86">
        <template #default="{ row }"><StatusTag v-bind="statusTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" type="primary" plain data-testid="view-finished-receipt" @click="open(row)">
            查看
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <span>暂无符合条件的入库记录</span>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <BatchDialog v-model="batchVisible" :target="batchTarget" :removing="removing" @show="show" @remove="remove" />
    <RecordDialog
      v-model="visible"
      :detail="detail"
      :loading="detailLoading"
      :error="detailError"
      :removing="removing"
      @remove="remove"
    />
    <RemoveGuide
      v-if="removeGuiding"
      :opened="openedReceipts"
      :asking="Boolean(removing)"
      :empty="!rows.length"
      :loading="loading || detailLoading"
      :removed-count="removedCount"
      @close="removeGuiding = false"
    />
  </ListPage>
</template>
