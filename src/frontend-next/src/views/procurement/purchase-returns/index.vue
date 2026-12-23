<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import { materialAttributeFields, materialSpecificationValue } from '@/utils/materialAttributes';
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PurchaseReturnConfirmDialog from '@/components/procurement/PurchaseReturnConfirmDialog.vue';
import SupplierAmountPopover from '@/components/procurement/SupplierAmountPopover.vue';
import type { PurchaseReturn } from '@/types/purchaseReturn';
import { isPending, materialField, statusTag, statuses } from './return-display';
import { useReturnAccess } from './use-return-access';
import { useReturnAdvance } from './use-return-advance';
import { useReturnList } from './use-return-list';

const route = useRoute();
const router = useRouter();
const { isProcurementView, purchaseScope, canView, canAdvance } = useReturnAccess();
const list = useReturnList(purchaseScope, canView);
const { rows, total, loading, error: rowsError, draft: filters, state, purchaseOrderId } = list;
const { options, optionsLoading, optionsError, loadRows, loadOptions } = list;
const {
  busyId,
  confirmationVisible,
  confirmationSubmitting,
  confirmationRecord,
  confirmationAction,
  answerConfirmation,
  closeDialog,
  viewDetails,
  advance
} = useReturnAdvance({ loading, canAdvance, loadRows, loadFirstPage: () => list.changePage(1) });

const returnFrom = computed(() => {
  const { from } = route.query;
  return from === 'inbound' || from === 'orders' ? from : '';
});
const backLabel = computed(() => {
  if (returnFrom.value === 'inbound') return '返回采购入库';
  return purchaseScope.value === 'PACKAGING' ? '返回包材采购' : '返回采购需求';
});

function goBack() {
  const orders = purchaseScope.value === 'PACKAGING' ? 'packaging-purchases' : 'purchase-orders';
  router.push({ name: returnFrom.value === 'inbound' ? 'purchase-inbounds' : orders });
}

/** 正在推进退货时列表不能动，否则确认的单据可能已不在眼前 */
function whenIdle(action: () => void) {
  if (!busyId.value) action();
}
const search = () => whenIdle(list.search);
const resetFilters = () => whenIdle(list.reset);

const asReturn = (row: unknown) => row as PurchaseReturn;

onMounted(() => {
  loadRows();
  loadOptions();
});
</script>

<template>
  <div v-if="!canView" class="h-full flex-col-center gap-8px">
    <h1 class="text-15px font-600">无权查看退货明细</h1>
    <p class="text-secondary">请联系管理员开通采购、仓库入库或品质确认权限。</p>
  </div>
  <ListPage v-else :title="purchaseOrderId ? '品质与退货明细' : '退货明细'">
    <template #actions>
      <span class="self-center text-secondary">
        {{ (purchaseOrderId && rows[0]?.order_number) || '品质确认退货数量后生成退货单' }}
      </span>
      <ElButton v-if="returnFrom" @click="goBack">{{ backLabel }}</ElButton>
    </template>

    <template #notice>
      <ElAlert v-if="optionsError" class="shrink-0" type="warning" :title="optionsError" :closable="false" show-icon>
        <ElButton link :disabled="Boolean(busyId)" @click="loadOptions">重试供应商</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <ListFilters label="退货查询" @search="search" @reset="resetFilters">
        <ListSearch
          v-model="filters.q"
          label="搜索退货记录"
          placeholder="搜索单号、供应商"
          title="支持生产任务单号、退货单号、采购单号、供应商名称"
          maxlength="200"
          :disabled="Boolean(busyId)"
          @search="search"
        />
        <ElSelect
          v-model="filters.supplier"
          aria-label="供应商"
          placeholder="供应商：全部"
          clearable
          filterable
          :disabled="Boolean(busyId)"
          :loading="optionsLoading"
          @change="search"
        >
          <ElOption
            v-for="supplier in options.suppliers"
            :key="supplier.id"
            :value="supplier.id"
            :label="supplier.supplier_name"
          />
        </ElSelect>
        <ElSelect
          v-model="filters.status"
          aria-label="退货状态"
          placeholder="退货状态：全部"
          clearable
          :disabled="Boolean(busyId)"
          @change="search"
        >
          <ElOption v-for="status in statuses" :key="status.value" :value="status.value" :label="status.label" />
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
      :error="rowsError"
      error-title="退货记录加载失败"
      @retry="whenIdle(loadRows)"
      @update:page="page => whenIdle(() => list.changePage(page))"
      @update:page-size="size => whenIdle(() => list.changePageSize(size))"
    >
      <ElTableColumn label="任务 / 打样单号、退货单号" width="180" fixed="left">
        <template #default="{ row }">
          <div class="ellipsis-text font-500">{{ row.production_task_number || row.sample_number || '—' }}</div>
          <div class="ellipsis-text text-secondary" :title="row.return_number">{{ row.return_number }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购单号 / 入库单号" width="140">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.order_number">{{ row.order_number || '—' }}</div>
          <div class="ellipsis-text text-secondary" :title="row.inbound_number">{{ row.inbound_number || '—' }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="品名 / 规格" min-width="140">
        <template #default="{ row }">
          <div data-testid="return-materials">
            <template v-for="(line, index) in asReturn(row).lines" :key="line.id">
              <template v-if="index">、</template>
              <BomAttributesTooltip :fields="materialAttributeFields(line)">
                {{ line.part_name || line.material || '—' }}
              </BomAttributesTooltip>
            </template>
            <span v-if="!row.lines.length">—</span>
          </div>
          <div class="text-secondary" data-testid="return-specifications">
            {{ asReturn(row).lines.map(materialSpecificationValue).join('、') || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色 / 材质" min-width="90">
        <template #default="{ row }">
          <div>{{ materialField(asReturn(row), 'color') }}</div>
          <div class="text-secondary">{{ materialField(asReturn(row), 'material') }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商 / 退货金额" min-width="130">
        <template #default="{ row }">
          <SupplierAmountPopover
            :suppliers="[{ supplier_name: row.supplier_name || '—', total_amount: row.return_amount }]"
            :currency="row.currency_code"
            amount-title="本次退货金额"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="明细项数" width="76" align="right">
        <template #default="{ row }">{{ row.lines.length }} 项</template>
      </ElTableColumn>
      <ElTableColumn label="退货状态" width="92">
        <template #default="{ row }">
          <StatusTag :tone="statusTag(asReturn(row)).tone" :label="statusTag(asReturn(row)).label" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="生成时间" width="130">
        <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
      </ElTableColumn>
      <ElTableColumn label="采购确认 / 完成时间" width="140">
        <template #default="{ row }">
          <div>{{ formatDateTime(row.confirmed_at) }}</div>
          <div class="text-secondary">{{ formatDateTime(row.completed_at) }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="76" fixed="right">
        <template #default="{ row }">
          <ElButton
            v-if="row.status === 'COMPLETED'"
            size="small"
            type="primary"
            plain
            @click="viewDetails(asReturn(row))"
          >
            查看
          </ElButton>
          <ElButton
            v-else-if="isProcurementView"
            size="small"
            type="primary"
            plain
            :disabled="!canAdvance(asReturn(row)) || Boolean(busyId) || loading || !isPending(asReturn(row))"
            :loading="busyId === row.id"
            :title="canAdvance(asReturn(row)) ? undefined : '没有此退货操作权限'"
            @click="advance(asReturn(row))"
          >
            {{ row.status === 'QUALITY_GENERATED' ? '确认' : '完成' }}
          </ElButton>
          <span v-else class="text-secondary" title="由采购确认和完成退货">仅跟踪</span>
        </template>
      </ElTableColumn>
      <template #empty><span class="text-secondary">暂无符合条件的退货记录</span></template>
    </ListTable>

    <PurchaseReturnConfirmDialog
      :visible="confirmationVisible"
      :record="confirmationRecord"
      :submitting="confirmationSubmitting"
      :action="confirmationAction"
      @cancel="closeDialog"
      @confirm="answerConfirmation(true)"
    />
  </ListPage>
</template>
