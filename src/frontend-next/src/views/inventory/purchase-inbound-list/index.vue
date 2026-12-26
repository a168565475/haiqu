<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import DocGuideEntry from '@/components/guide/doc-guide-entry.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import SupplierAmountPopover from '@/components/procurement/SupplierAmountPopover.vue';
import { useLocalPaging } from '../use-local-paging';
import {
  displayProductField,
  pendingQualityText,
  pendingSupplierText,
  productNote,
  receiptProgress,
  receivingStates,
  returnNote,
  rowActions,
  sourceNumber,
  statusOptions,
  supplierText
} from './inbound-order';
import DirectReceivingDialog from './modules/direct-receiving-dialog.vue';
import ProgressCell from './modules/progress-cell.vue';
import { receivingGuide } from './receiving-docs';
import { useInboundOrders } from './use-inbound-orders';

const {
  canReceive,
  canView,
  directPicker,
  filteredRows,
  loading,
  listReady,
  loadError,
  keyword,
  workflowStatus,
  loadRows,
  reset,
  canOpenReceiving,
  openReceiving,
  rowClicked,
  runAction
} = useInboundOrders();
const { page, pageSize, pageRows } = useLocalPaging(filteredRows);
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看采购入库</h1>
    <p class="text-secondary">请联系管理员开通仓库入库或品质确认权限。</p>
  </section>
  <ListPage v-else title="采购入库" data-testid="purchase-inbound-list-page">
    <template v-if="canReceive" #actions>
      <DocGuideEntry :guides="[receivingGuide]" @pick="openReceiving($event.row, $event.section, true)" />
      <ElButton type="primary" title="列表里找不到的任务单，在这里按单号找出来收货" @click="directPicker = true">
        直接入库
      </ElButton>
    </template>
    <template #filters>
      <ListFilters label="采购入库查询" @search="loadRows" @reset="reset">
        <ListSearch
          v-model="keyword"
          label="搜索采购入库"
          placeholder="供应商 / 任务单号 / 采购单号"
          title="支持供应商名称、生产任务单号、采购单号、入库单号、销售单或打样单"
          maxlength="200"
          @search="loadRows"
        />
        <ElSelect v-model="workflowStatus" clearable aria-label="采购入库状态" placeholder="全部入库状态">
          <ElOption v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </ListFilters>
    </template>

    <ListTable
      v-model:page="page"
      v-model:page-size="pageSize"
      class="is-two-line cursor-pointer"
      aria-label="采购入库列表"
      :rows="pageRows"
      :total="filteredRows.length"
      :loading="loading"
      :error="loadError"
      error-title="无法显示采购入库"
      @retry="loadRows"
      @row-click="rowClicked"
    >
      <ElTableColumn label="生产任务/打样单号" min-width="150">
        <template #default="{ row }">
          <strong class="block ellipsis-text font-500" :title="sourceNumber(row)">{{ sourceNumber(row) }}</strong>
          <span
            v-if="!row.task_receipts"
            class="block ellipsis-text text-12px text-secondary"
            :title="`采购单号 ${row.order_number || '—'}`"
          >
            {{ row.order_number || '—' }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="品名" min-width="160">
        <template #default="{ row }">
          <span class="block ellipsis-text" :title="displayProductField(row, 'product_name')">
            {{ displayProductField(row, 'product_name') }}
          </span>
          <span class="block ellipsis-text text-12px text-secondary" :title="productNote(row)">
            {{ productNote(row) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ displayProductField(row, 'color_name') }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="76" show-overflow-tooltip>
        <template #default="{ row }">{{ displayProductField(row, 'material') }}</template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="124">
        <template #default="{ row }">
          <SupplierAmountPopover
            v-if="row.supplier_summary?.length"
            :suppliers="row.supplier_summary"
            :currency="row.currency_code"
          />
          <span v-else>{{ supplierText(row) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="还没到齐的供应商" min-width="148">
        <template #default="{ row }">
          <ElTooltip placement="top" :show-after="200" :disabled="!row.pending_suppliers?.length">
            <template #content>
              <div v-for="name in row.pending_suppliers" :key="name">{{ name }}</div>
            </template>
            <span class="block ellipsis-text" data-testid="pending-suppliers">{{ pendingSupplierText(row) }}</span>
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn label="材料明细" width="92" align="right">
        <template #default="{ row }">
          <span class="block">共 {{ row.line_count }} 项</span>
          <span class="block text-12px text-secondary">
            待收
            <span data-testid="remaining-receipt-lines">{{ row.remaining_line_count }} 项</span>
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="到货进度" width="144">
        <template #default="{ row }"><ProgressCell :percent="receiptProgress(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="收货状态" width="112">
        <template #default="{ row }">
          <StatusTag
            v-bind="receivingStates[row.receiving_status as keyof typeof receivingStates]"
            data-testid="receiving-status"
          />
          <small v-if="returnNote(row)" class="block text-12px text-secondary">{{ returnNote(row) }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="待质检" width="84">
        <template #default="{ row }">
          <span data-testid="pending-quality-batches">
            <StatusTag v-if="pendingQualityText(row)" tone="waiting" :label="pendingQualityText(row)" />
            <template v-else>—</template>
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="140">
        <template #default="{ row }">{{ formatDateTime(row.updated_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="172" fixed="right">
        <template #default="{ row }">
          <div class="cursor-default" @click.stop>
            <RowActions
              :label="`${row.task_receipts ? row.production_task_number : row.order_number} 更多操作`"
              :actions="rowActions(row, canOpenReceiving(row))"
              @select="runAction(row, $event)"
            />
          </div>
        </template>
      </ElTableColumn>
      <template #empty>{{ listReady ? '暂无采购入库订单' : '正在加载采购入库…' }}</template>
    </ListTable>
  </ListPage>
  <DirectReceivingDialog v-if="canReceive && directPicker" v-model="directPicker" />
</template>
