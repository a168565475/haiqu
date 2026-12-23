<script setup lang="ts">
import { onMounted } from 'vue';
import { useRouter } from 'vue-router';
import type { RouteLocationRaw } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import { fetchPurchaseOrders } from '@/api/purchaseOrders';
import { useListPage } from '@/hooks/use-list-page';
import { formatDate, formatDateTime } from '@/utils/format';
import CellLink from '@/components/list/cell-link.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PurchaseOrderCompleteDialog from '@/components/procurement/PurchaseOrderCompleteDialog.vue';
import SupplierAmountPopover from '@/components/procurement/SupplierAmountPopover.vue';
import type { PurchaseOrderListItem } from '@/types/purchaseOrder';
import type { RowAction } from '@/components/list/row-action';
import {
  inboundStatusTone,
  orderAmount,
  orderProducts,
  orderSource,
  orderStatusTone,
  productField,
  returnActionLabel,
  supplierProgress
} from '../order-display';
import { orderErrorMessage } from '../order-error';
import { buildOrderQuery, newOrderFilters } from '../order-query';
import type { OrderFilters as OrderFilterValues } from '../order-query';
import { isPurchasing, useOrderCompletion } from '../use-order-completion';
import { useOrderOptions } from '../use-order-options';
import { useOrderRemoval } from '../use-order-removal';
import { usePurchaseAccess } from '../use-purchase-access';
import OrderFilters from './order-filters.vue';
import ProductCell from './product-cell.vue';

const router = useRouter();
const { canAdd, canDelete, canSubmit, canEdit, canComplete } = usePurchaseAccess();
const { options, optionsError, statusOptions, loadOptions } = useOrderOptions();

const list = useListPage<PurchaseOrderListItem, OrderFilterValues>({
  filters: newOrderFilters,
  ordering: '-updated_at',
  fetch: state => fetchPurchaseOrders(buildOrderQuery(state)),
  errorMessage: error => orderErrorMessage(error, '采购订单列表加载失败，请稍后重试。')
});
const { rows, total, loading, error: listError, draft, state, hasFilters } = list;

const reloadAll = () => Promise.all([list.load(), loadOptions()]);
const { deletingId, removeOrder } = useOrderRemoval(reloadAll);
const {
  completingId,
  completionVisible,
  completionSubmitting,
  completionSnapshot,
  finishPurchase,
  closeCompletion,
  submitCompletion
} = useOrderCompletion(canComplete, reloadAll);

/** ElTableColumn 的 row 没有类型，在模板里传给业务函数前标明 */
const asOrder = (row: unknown) => row as PurchaseOrderListItem;

const detailRoute = (id: string): RouteLocationRaw => ({ name: 'purchase-order-detail', params: { id } });

function openCreate() {
  router.push({ name: 'purchase-order-create' });
}

type OrderAction = 'returns' | 'details' | 'confirm' | 'sheets' | 'complete' | 'delete';

function rowActions(row: PurchaseOrderListItem): Array<RowAction<OrderAction>> {
  const returnLabel = returnActionLabel(row);
  const actions: Array<RowAction<OrderAction>> = [];
  actions.push({ key: 'details', label: '查看' });
  if (returnLabel) actions.push({ key: 'returns', label: returnLabel });
  if (canAdd.value && canSubmit.value && row.status === 'DRAFT') actions.push({ key: 'confirm', label: '确认' });
  if (canEdit.value && row.status === 'SUBMITTED') actions.push({ key: 'confirm', label: '编辑采购订单' });
  if (row.status !== 'DRAFT') actions.push({ key: 'sheets', label: '采购表' });
  if (canComplete.value && isPurchasing(row)) {
    actions.push({
      key: 'complete',
      label: '完成采购',
      disabled: !row.completion?.can_complete,
      title: row.completion?.blocked_reason || undefined
    });
  }
  if (canDelete.value && row.status !== 'COMPLETED') {
    actions.push({ key: 'delete', label: '删除', danger: true, divided: true });
  }
  const busy = deletingId.value === row.id || completingId.value === row.id;
  return busy ? actions.map(action => ({ ...action, disabled: true })) : actions;
}

const actionHandlers: Record<OrderAction, (row: PurchaseOrderListItem) => unknown> = {
  returns: row =>
    router.push({ name: 'purchase-return-records', query: { purchase_order_id: row.id, from: 'orders' } }),
  details: row => router.push(detailRoute(row.id)),
  confirm: row => router.push({ name: 'purchase-order-confirm', params: { id: row.id } }),
  sheets: row => router.push({ name: 'supplier-purchase-sheets', query: { purchase_order_id: row.id } }),
  complete: finishPurchase,
  delete: removeOrder
};

onMounted(reloadAll);
</script>

<template>
  <ListPage title="采购订单">
    <template #actions>
      <ElButton v-if="canAdd" type="primary" :icon="Plus" @click="openCreate">新建采购订单</ElButton>
    </template>

    <template v-if="optionsError" #notice>
      <ElAlert class="shrink-0" type="error" :title="optionsError" :closable="false" show-icon>
        <ElButton link type="primary" @click="loadOptions">重试选项</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <OrderFilters
        v-model="draft"
        :options="options"
        :status-options="statusOptions"
        @search="list.search"
        @reset="list.reset"
      />
    </template>

    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="listError"
      error-title="采购订单加载失败"
      @retry="reloadAll"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="采购单号" min-width="144" fixed="left">
        <template #default="{ row }"><CellLink :to="detailRoute(row.id)" :text="row.order_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="订单来源" min-width="162">
        <template #default="{ row }">
          <div class="flex-y-center gap-6px" data-testid="purchase-order-source">
            <span class="min-w-0 ellipsis-text" :title="orderSource(asOrder(row)).number">
              {{ orderSource(asOrder(row)).number }}
            </span>
            <span class="shrink-0 text-12px text-secondary">{{ orderSource(asOrder(row)).label }}</span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="交期" width="94">
        <template #default="{ row }">{{ formatDate(row.delivery_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="140">
        <template #default="{ row }">
          <template v-if="row.source_type === 'SAMPLE'">样品采购需求 {{ row.line_count }}项</template>
          <ProductCell v-else-if="row.product_summary.length" :products="orderProducts(asOrder(row))" />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="96" show-overflow-tooltip>
        <template #default="{ row }">{{ productField(asOrder(row), 'specification') }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="80" show-overflow-tooltip>
        <template #default="{ row }">{{ productField(asOrder(row), 'color_name') }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ productField(asOrder(row), 'material') }}</template>
      </ElTableColumn>
      <ElTableColumn label="供应商进度" width="112">
        <template #default="{ row }">
          <SupplierAmountPopover
            :suppliers="row.supplier_summary || []"
            :currency="row.currency_code"
            :label="supplierProgress(asOrder(row))"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购金额" min-width="104" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ orderAmount(asOrder(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购状态" width="102">
        <template #default="{ row }">
          <StatusTag
            :label="row.status_display"
            :tone="orderStatusTone[asOrder(row).status]"
            :title="row.completion_remark || undefined"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="入库情况" width="144">
        <template #default="{ row }">
          <StatusTag
            v-if="row.completion?.inbound_status_display"
            :label="row.completion.inbound_status_display"
            :tone="inboundStatusTone[asOrder(row).completion!.inbound_status]"
            :title="row.completion.inbound_status_display"
            data-testid="purchase-inbound-status"
          />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="更新时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.updated_at || row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="136" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.order_number} 选择操作`"
            :actions="rowActions(asOrder(row))"
            @select="actionHandlers[$event](asOrder(row))"
          />
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合当前条件的采购订单' : '暂无采购订单' }}</strong>
        <p class="text-secondary">调整筛选条件，或选择生产订单、打样单新建采购订单。</p>
        <ElButton v-if="canAdd" type="primary" :icon="Plus" @click="openCreate">新建采购订单</ElButton>
      </template>
    </ListTable>

    <PurchaseOrderCompleteDialog
      :visible="completionVisible"
      :record="completionSnapshot?.data ?? null"
      :submitting="completionSubmitting"
      @cancel="closeCompletion"
      @confirm="submitCompletion"
    />
  </ListPage>
</template>
