<script setup lang="ts">
import type { TableColumnCtx } from 'element-plus';
import { formatAmount } from '@/utils/format';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import ReceiptBatchColors from '../ReceiptBatchColors.vue';
import { useOutboundRecords } from './use-outbound-records';
import type { OutboundRow } from './use-outbound-records';

const list = useOutboundRecords();
const { rows, total, loading, error, draft, state, hasFilters, options, optionsError, scoped, load, search } = list;

/** 这些列属于整张出货单，跨任务的单据合并显示 */
const documentColumns = ['document', 'shipment', 'fee', 'actions'];
function mergeDocument({ row, column }: { row: OutboundRow; column: TableColumnCtx<OutboundRow> }) {
  if (!documentColumns.includes(column.columnKey ?? '')) return [1, 1];
  return row.span ? [row.span, 1] : [0, 0];
}

/** 汇总里有几种单位时数量已自带单位，不再补一次 */
function quantityText(row: OutboundRow, field: 'order_quantity' | 'received_quantity' | 'outbound_quantity') {
  const text = row.line?.[field];
  if (!text || text === '—') return '—';
  const unit = row.line!.unit_name;
  return unit === '—' || unit.includes('、') ? text : `${text} ${unit}`;
}
const fee = (value: string | number | null | undefined) => formatAmount(String(value || 0), '');
</script>

<template>
  <ListPage title="成品出库记录">
    <template v-if="scoped || optionsError" #notice>
      <div v-if="scoped" class="flex-y-center gap-12px">
        <span>当前只显示所选生产任务或产品的出库记录</span>
        <ElButton link type="primary" @click="list.clearScope">查看全部</ElButton>
      </div>
      <ElAlert v-if="optionsError" :title="optionsError" type="error" :closable="false" show-icon>
        <ElButton link type="primary" @click="list.loadOptions">重新读取仓库</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <ListFilters label="筛选成品出库记录" @search="search" @reset="list.reset">
        <ListSearch
          v-model="draft.q"
          class="w-224px!"
          label="搜索出货单号、生产任务单号或产品信息"
          placeholder="单号或产品信息"
          @search="search"
        />
        <ElSelect v-model="draft.warehouse_id" clearable placeholder="全部仓库" aria-label="出库仓库" @change="search">
          <ElOption v-for="item in options.warehouses" :key="item.id" :value="item.id" :label="item.warehouse_name" />
        </ElSelect>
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
      error-title="成品出库记录加载失败"
      :span-method="mergeDocument"
      @retry="load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="任务单号 / 原单号" min-width="150" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-500">
            {{ row.line?.task_number_snapshot || row.document.task_number_snapshot || '—' }}
          </strong>
        </template>
      </ElTableColumn>
      <ElTableColumn
        column-key="document"
        label="出货单号"
        prop="document.outbound_number"
        min-width="140"
        fixed="left"
        show-overflow-tooltip
      />
      <ElTableColumn label="品名 / 规格" min-width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.line?.product_name_snapshot">
            {{ row.line?.product_name_snapshot || '—' }}
          </div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.line?.specification_snapshot">
            {{ row.line?.specification_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="108">
        <template #default="{ row }">
          <ReceiptBatchColors
            v-if="row.line?.products.length > 1"
            :products="row.line.products"
            quantity-label="本次出库"
          />
          <div v-else class="ellipsis-text" :title="row.line?.products[0]?.color">
            {{ row.line?.products[0]?.color || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="出库数量" min-width="100" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ quantityText(row, 'outbound_quantity') }}</template>
      </ElTableColumn>
      <ElTableColumn label="订单数量" min-width="96" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ quantityText(row, 'order_quantity') }}</template>
      </ElTableColumn>
      <ElTableColumn label="入库数量" min-width="96" align="right" show-overflow-tooltip>
        <template #header><span title="来源入库批次的原始入库数量">入库数量</span></template>
        <template #default="{ row }">{{ quantityText(row, 'received_quantity') }}</template>
      </ElTableColumn>
      <ElTableColumn label="出库仓库 / 库位" min-width="124">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.line?.warehouse_name">{{ row.line?.warehouse_name || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.line?.location_number">
            {{ row.line?.location_number || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源入库批次" min-width="136" show-overflow-tooltip>
        <template #default="{ row }">{{ row.line?.receipt_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品编码 / 货号" min-width="124">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.line?.product_code_snapshot">
            {{ row.line?.product_code_snapshot || '—' }}
          </div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.line?.item_number_snapshot">
            {{ row.line?.item_number_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="90" show-overflow-tooltip>
        <template #default="{ row }">{{ row.line?.material_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn column-key="shipment" label="出货日期 / 负责人" min-width="128">
        <template #default="{ row }">
          <div>{{ row.document.shipment_date || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary">
            {{ row.document.responsible_employee_name || row.document.responsible_name_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn column-key="fee" label="装卸费用" min-width="84" align="right">
        <template #default="{ row }">{{ fee(row.document.loading_fee) }}</template>
      </ElTableColumn>
      <ElTableColumn column-key="fee" label="其他费用" min-width="84" align="right">
        <template #default="{ row }">{{ fee(row.document.other_fee) }}</template>
      </ElTableColumn>
      <ElTableColumn column-key="actions" label="操作" width="104" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" @click="list.goDetail(row.document.id)">查看出货单</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <span>{{ hasFilters ? '没有符合当前条件的出库记录' : '暂无出库记录' }}</span>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>
