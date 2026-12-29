<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import { deleteInternalReceiptRecord } from '@/api/internalReceipts';
import { formatDate } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import ReceiptBatchColors from '@/views/inventory/ReceiptBatchColors.vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import GuideEntry from '../guide/guide-entry.vue';
import { usePlanAccess } from '../plan-list/use-plan-access';
import { useReceiptRemoval } from '../receipt-removal/use-receipt-removal';
import DetailDialog from './modules/detail-dialog.vue';
import { batchProduct, receiptNumbers, rowQuantity, specification, statusTag } from './receipt-display';
import { useReceiptDetail } from './use-receipt-detail';
import { receiptErrorMessage, useSemiRecords } from './use-semi-records';

/** 车间查看自己交的货；仓库还没收的，填错了可以删掉重填 */
const { canReceiveSemi, canDeleteSemi } = usePlanAccess();
const { visible, detail, detailLoading, detailError, open, close } = useReceiptDetail();
const list = useSemiRecords(close);
const { rows, total, loading, error, draft, state, hasFilters, load, search, reset } = list;

const { removing, removedCount, remove } = useReceiptRemoval({
  request: deleteInternalReceiptRecord,
  errorMessage: receiptErrorMessage,
  refresh: () => {
    close();
    return load();
  }
});
const openedReceipts = computed(() => {
  if (!visible.value || !detail.value) return [];
  return detail.value.batch_items?.length ? detail.value.batch_items : [detail.value];
});

/** 点了引导才加载 */
const RemoveGuide = defineAsyncComponent(() => import('../receipt-removal/remove-guide.vue'));
const removeGuiding = ref(false);
const extraGuides = computed(() => (canDeleteSemi.value ? [{ key: 'semi-remove', title: '教我删填错的入库' }] : []));

const batchProducts = (row: SemiReceiptRecord) => (row.batch_items ?? []).map(batchProduct);

onMounted(load);
</script>

<template>
  <ListPage title="半成品入库记录">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <GuideEntry :topics="canReceiveSemi ? ['semi'] : []" :extras="extraGuides" @extra="removeGuiding = true" />
    </template>

    <template #filters>
      <ListFilters label="筛选半成品入库记录" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.search"
          class="w-224px!"
          label="搜索入库单号、生产订单、产品或部位"
          placeholder="单号、订单、产品或部位"
          @search="search"
        />
        <ElDatePicker
          v-model="draft.dates"
          class="w-256px! flex-none!"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="入库开始日期"
          end-placeholder="入库结束日期"
          @change="search"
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
      error-title="半成品入库记录加载失败"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="任务单号 / 入库单号" min-width="158" fixed="left">
        <template #default="{ row }">
          <strong class="block ellipsis-text font-500" :title="row.production_order">
            {{ row.production_order || '—' }}
          </strong>
          <div class="ellipsis-text text-12px text-secondary" :title="receiptNumbers(row)">
            {{ row.receipt_number }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="product" label="产品" min-width="126" show-overflow-tooltip />
      <ElTableColumn label="颜色" min-width="112">
        <template #default="{ row }">
          <ReceiptBatchColors v-if="row.batch_items?.length" :products="batchProducts(row)" />
          <div v-else class="ellipsis-text" :title="row.attributes.color">{{ row.attributes.color || '—' }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="材质 / 规格" min-width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.attributes.material">{{ row.attributes.material || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="specification(row.attributes)">
            {{ specification(row.attributes) }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="品类" min-width="80" show-overflow-tooltip>
        <template #default="{ row }">{{ row.attributes.category || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源 / 加工阶段" min-width="120">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.source_display">{{ row.source_display }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.stage">{{ row.stage || '—' }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="数量" min-width="112" align="right">
        <template #default="{ row }">{{ rowQuantity(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="入库日期 / 提交人" min-width="132">
        <template #default="{ row }">
          <div>{{ formatDate(row.receipt_date) }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.submitted_by" data-testid="submitter">
            {{ row.submitted_by || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="86">
        <template #default="{ row }"><StatusTag v-bind="statusTag(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <ElButton size="small" type="primary" plain data-testid="view-semi-receipt" @click="open(row)">查看</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的入库记录' : '暂无入库记录' }}</span>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <DetailDialog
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
