<script setup lang="ts">
import { onMounted } from 'vue';
import { formatQuantity } from '@/utils/format';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { MaterialStockRecordDirection } from '@/types/materialStockRecords';
import OutboundSummary from '../OutboundSummary.vue';
import RecordDialog from './modules/record-dialog.vue';
import { useRecordDetail } from './use-record-detail';
import { useStockRecords } from './use-stock-records';

const props = defineProps<{ direction: MaterialStockRecordDirection }>();

const list = useStockRecords(props);
const {
  rows,
  total,
  loading,
  error,
  draft,
  state,
  outgoing,
  title,
  section,
  visibleSections,
  hasFilters,
  search,
  reset,
  selectSection
} = list;
const { detail, detailOpen, purchaseDocument, detailLoading, detailError, show, dismiss } = useRecordDetail();

onMounted(list.load);
</script>

<template>
  <ListPage :title="title">
    <template #filters>
      <ListFilters :label="`筛选${title}`" @search="search" @reset="reset">
        <ListSearch
          v-model="draft.task_number"
          label="生产任务单号"
          placeholder="生产任务单号"
          maxlength="50"
          @search="search"
        />
        <ListSearch
          v-model="draft.q"
          label="品名、规格或原单号"
          placeholder="品名、规格或原单号"
          maxlength="200"
          @search="search"
        />
        <ElDatePicker
          v-model="draft.dates"
          class="w-256px! flex-none!"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          @change="search"
        />
      </ListFilters>
    </template>

    <UnderlineTabs
      class="shrink-0 px-12px pb-8px"
      label="材料分区"
      :items="visibleSections"
      :model-value="section"
      @update:model-value="selectSection"
    />

    <ListTable
      :key="direction"
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="error"
      :error-title="`${title}加载失败`"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn prop="task_number" label="生产任务单号" min-width="132" fixed="left" show-overflow-tooltip />
      <ElTableColumn :label="outgoing ? '出库单号' : '原单号'" min-width="146" show-overflow-tooltip>
        <template #default="{ row }">{{ row.outbound?.number || row.voucher_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="business_date" :label="outgoing ? '出库日期' : '入库日期'" width="108" />
      <ElTableColumn prop="movement_label" label="类型" min-width="104" show-overflow-tooltip />
      <template v-if="outgoing">
        <ElTableColumn label="领料车间" min-width="104" show-overflow-tooltip>
          <template #default="{ row }">{{ row.outbound?.workshop || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="材料" min-width="164">
          <template #default="{ row }">
            <OutboundSummary v-if="row.outbound" :lines="row.outbound.lines" />
            <div v-else class="ellipsis-text" :title="row.item_name">{{ row.item_name }}</div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="本次出库" min-width="104" align="right">
          <template #default="{ row }">
            <template v-if="row.outbound?.lines.length > 1">{{ row.outbound.lines.length }} 项</template>
            <template v-else>{{ formatQuantity(row.actual_quantity, row.stock_unit) }}</template>
          </template>
        </ElTableColumn>
      </template>
      <template v-else>
        <ElTableColumn prop="item_name" label="品名" min-width="132" show-overflow-tooltip />
        <ElTableColumn label="规格／箱规" min-width="132" show-overflow-tooltip>
          <template #default="{ row }">{{ row.specification || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="颜色" min-width="84" show-overflow-tooltip>
          <template #default="{ row }">{{ row.color || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="实收数量" min-width="104" align="right">
          <template #default="{ row }">{{ formatQuantity(row.actual_quantity, row.stock_unit) }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn prop="warehouse_name" label="仓库" min-width="108" show-overflow-tooltip />
      <ElTableColumn prop="zone_name" label="库区" min-width="100" show-overflow-tooltip />
      <ElTableColumn label="供应商／加工点" min-width="124" show-overflow-tooltip>
        <template #default="{ row }">{{ row.counterparty || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="outgoing" label="领用人" min-width="88" show-overflow-tooltip>
        <template #default="{ row }">{{ row.recipient_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn :label="outgoing ? '发料／经手人' : '收料人'" min-width="104" show-overflow-tooltip>
        <template #default="{ row }">{{ row.actor_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="92" fixed="right">
        <template #default="{ row }">
          <RowActions label="记录操作" :actions="[{ key: 'view', label: '查看' }]" @select="show(row)" />
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的记录' : '当前分区暂无记录' }}</span>
        <ElButton v-if="hasFilters" @click="reset">清除筛选</ElButton>
      </template>
    </ListTable>

    <RecordDialog
      v-model="detailOpen"
      :detail="detail"
      :purchase-document="purchaseDocument"
      :loading="detailLoading"
      :error="detailError"
      @closed="dismiss"
    />
  </ListPage>
</template>
