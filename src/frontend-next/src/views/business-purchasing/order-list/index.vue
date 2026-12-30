<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Download, Plus, Refresh } from '@element-plus/icons-vue';
import { exportBizOrders, fetchBizOptions, fetchBizOrders } from '@/api/businessPurchasing';
import { useListPage } from '@/hooks/use-list-page';
import { downloadBlob } from '@/utils/download';
import { formatAmount, formatDate, formatQuantity } from '@/utils/format';
import type { BizOptions, OrderRow } from '@/types/businessPurchasing';
import CellLink from '@/components/list/cell-link.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { bizError, useBizAccess } from '../shared/biz-access';
import { removeOrder } from '../shared/delete';
import { STAGE_OPTIONS, stageTone } from '../shared/order-status';
import { invoiceLabels, invoiceTone } from '../shared/payment-status';

const router = useRouter();
const can = useBizAccess();
const options = ref<BizOptions>();
const chosen = (filters: object) => Object.fromEntries(Object.entries(filters).filter(([, value]) => value));
const list = useListPage<
  OrderRow,
  {
    q: string;
    supplier: string;
    salesperson: string;
    order_follower: string;
    status: string;
    stage: string;
    original: string;
    payment: string;
    invoice: string;
    delivery_from: string;
    delivery_to: string;
  }
>({
  filters: () => ({
    q: '',
    supplier: '',
    salesperson: '',
    order_follower: '',
    status: '',
    stage: '',
    original: '',
    payment: '',
    invoice: '',
    delivery_from: '',
    delivery_to: ''
  }),
  ordering: '',
  fetch: state =>
    fetchBizOrders({
      page: state.page,
      page_size: state.pageSize,
      ...chosen(state.filters)
    }),
  errorMessage: error => bizError(error, '订单加载失败，请稍后重试。'),
  refreshOnReturn: true
});
const { rows, total, loading, error: listError, draft, state, hasFilters } = list;
const exporting = ref(false);
async function download() {
  exporting.value = true;
  try {
    const { blob, filename } = await exportBizOrders(chosen(state.filters));
    downloadBlob(blob, filename ?? '下单付款登记.xlsx');
  } catch (error) {
    ElMessage.error(bizError(error, '导出失败，请重试。'));
  } finally {
    exporting.value = false;
  }
}
const remove = async (id: string) => {
  if (await removeOrder(id)) list.load();
};
const deliveryRange = computed<[string, string] | null>({
  get: () =>
    draft.delivery_from && draft.delivery_to ? ([draft.delivery_from, draft.delivery_to] as [string, string]) : null,
  set: value => {
    [draft.delivery_from, draft.delivery_to] = value ?? ['', ''];
  }
});
const sales = computed(() => options.value?.employees.filter(row => row.is_sales) ?? []);
const middle = computed(() => options.value?.employees.filter(row => row.is_middle) ?? []);
const unitPrice = (value: string) => (/^\d/.test(value) ? formatAmount(value, '') : value || '—');
const rowClass = ({ row }: { row: OrderRow }) => (row.status === 'CANCELLED' ? 'is-cancelled' : '');

onMounted(async () => {
  list.load();
  // 下拉读不到时列表照常能用
  options.value = await fetchBizOptions().catch(() => undefined);
});
</script>

<template>
  <ListPage title="购销订单">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="list.load">刷新</ElButton>
      <ElButton :icon="Download" :loading="exporting" @click="download">导出</ElButton>
      <ElButton
        v-if="can('change_bizorder')"
        type="primary"
        :icon="Plus"
        @click="router.push({ name: 'biz-order-create' })"
      >
        新建订单
      </ElButton>
    </template>
    <template #filters>
      <ListFilters label="订单查询" @search="list.search" @reset="list.reset">
        <ListSearch v-model="draft.q" label="搜索订单" placeholder="订单号、供应商、品名" @search="list.search" />
        <ElSelect v-model="draft.supplier" clearable filterable aria-label="供应商" placeholder="供应商：全部">
          <ElOption
            v-for="row in options?.suppliers"
            :key="row.id"
            :label="row.short_name || row.full_name"
            :value="row.id"
          />
        </ElSelect>
        <ElSelect v-model="draft.salesperson" clearable filterable aria-label="业务" placeholder="业务：全部">
          <ElOption v-for="row in sales" :key="row.id" :label="row.name" :value="row.id" />
        </ElSelect>
        <ElSelect v-model="draft.order_follower" clearable filterable aria-label="跟单" placeholder="跟单：全部">
          <ElOption v-for="row in middle" :key="row.id" :label="row.name" :value="row.id" />
        </ElSelect>
        <ElSelect v-model="draft.stage" clearable aria-label="走到哪一步" placeholder="走到哪：全部">
          <ElOption v-for="row in STAGE_OPTIONS" :key="row.value" :label="row.label" :value="row.value" />
        </ElSelect>
        <ElSelect v-model="draft.original" clearable aria-label="正本合同" placeholder="正本：全部">
          <ElOption label="已收到" value="RECEIVED" />
          <ElOption label="未收到" value="MISSING" />
        </ElSelect>
        <ElSelect v-model="draft.payment" clearable aria-label="付款情况" placeholder="付款：全部">
          <ElOption label="定金没付" value="DEPOSIT_DUE" />
          <ElOption label="还欠钱" value="OWING" />
          <ElOption label="付清了" value="SETTLED" />
        </ElSelect>
        <ElSelect v-model="draft.invoice" clearable aria-label="发票" placeholder="发票：全部">
          <ElOption label="没收齐" value="MISSING" />
          <ElOption label="已收到" value="RECEIVED" />
          <ElOption label="不含税" value="UNTAXED" />
        </ElSelect>
        <ElDatePicker
          v-model="deliveryRange"
          class="w-250px! flex-none!"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="交期从"
          end-placeholder="到"
        />
      </ListFilters>
    </template>
    <ListTable
      :rows="rows"
      :total="total"
      :page="state.page"
      :page-size="state.pageSize"
      :loading="loading"
      :error="listError"
      error-title="订单加载失败"
      :row-class-name="rowClass"
      @retry="list.load"
      @update:page="list.changePage"
      @update:page-size="list.changePageSize"
    >
      <ElTableColumn label="订单编号" min-width="120" fixed="left">
        <template #default="{ row }">
          <CellLink :to="{ name: 'biz-order-detail', params: { orderId: row.id } }" :text="row.order_no || '未填'" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="112">
        <template #default="{ row }">
          <StatusTag v-if="row.historic" label="旧合同" tone="neutral" />
          <StatusTag v-else :label="row.stage_label" :tone="stageTone[(row as OrderRow).stage]" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商" prop="supplier_full_name" min-width="180" show-overflow-tooltip />
      <ElTableColumn label="业务" prop="salesperson" width="90" show-overflow-tooltip />
      <ElTableColumn label="跟单" prop="order_follower" width="90" show-overflow-tooltip />
      <ElTableColumn label="验货" prop="inspector" width="90" show-overflow-tooltip />
      <ElTableColumn label="品名" prop="product_name" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="数量" width="90" align="right">
        <template #default="{ row }">{{ formatQuantity(row.quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="单价" width="90" align="right">
        <template #default="{ row }">{{ unitPrice(row.unit_price) }}</template>
      </ElTableColumn>
      <ElTableColumn label="总金额" width="120" align="right">
        <template #default="{ row }">{{ formatAmount(row.amount, '') }}</template>
      </ElTableColumn>
      <ElTableColumn label="付款方式" prop="payment_label" min-width="190" show-overflow-tooltip />
      <ElTableColumn label="定金金额" width="110" align="right">
        <template #default="{ row }">{{ formatAmount(row.deposit_amount, '') }}</template>
      </ElTableColumn>
      <ElTableColumn label="定金付款日期" width="116">
        <template #default="{ row }">{{ formatDate(row.deposit_paid_on) }}</template>
      </ElTableColumn>
      <ElTableColumn label="余款金额" width="120" align="right">
        <template #default="{ row }">{{ formatAmount(row.balance, '') }}</template>
      </ElTableColumn>
      <ElTableColumn label="余款付款日期" width="150">
        <template #default="{ row }">
          {{ formatDate(row.balance_paid_on) }}
          <span v-if="row.balance_paid_on && Number(row.owing) > 0" class="text-12px text-secondary">没付清</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="正本合同" width="96">
        <template #default="{ row }">
          <StatusTag v-if="row.original_received_on" label="已收到" tone="done" />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="发票" width="106">
        <template #default="{ row }">
          <StatusTag
            v-if="invoiceLabels[(row as OrderRow).invoice]"
            :label="invoiceLabels[(row as OrderRow).invoice]"
            :tone="invoiceTone[(row as OrderRow).invoice]"
          />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="交期" width="110">
        <template #default="{ row }">{{ formatDate(row.delivery_on) }}</template>
      </ElTableColumn>
      <ElTableColumn label="出货日期" width="110">
        <template #default="{ row }">{{ formatDate(row.shipped_on) }}</template>
      </ElTableColumn>
      <ElTableColumn label="出货数量" width="90" align="right">
        <template #default="{ row }">{{ row.shipped ? formatQuantity(row.shipped) : '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="发货数据" width="90" align="right">
        <template #default="{ row }">
          <span :class="{ 'is-off': row.difference && row.status !== 'CANCELLED' }">{{ row.difference ?? '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="备注" prop="internal_note" min-width="160" show-overflow-tooltip />
      <ElTableColumn v-if="can('change_bizorder')" label="操作" width="136" align="center" fixed="right">
        <template #default="{ row }">
          <ElButton
            size="small"
            plain
            @click="router.push({ name: 'biz-order-copy-create', params: { sourceId: row.id } })"
          >
            复制
          </ElButton>
          <ElButton class="ml-8px!" size="small" plain type="danger" @click="remove(row.id)">删除</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <strong class="text-ink font-600">{{ hasFilters ? '没有符合条件的订单' : '还没有订单' }}</strong>
        <ElButton v-if="hasFilters" @click="list.reset">清除筛选</ElButton>
      </template>
    </ListTable>
  </ListPage>
</template>

<style scoped>
.is-off {
  color: var(--erp-color-danger);
}

:deep(.is-cancelled) {
  color: var(--erp-color-text-secondary);
}
</style>
