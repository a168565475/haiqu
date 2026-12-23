<script setup lang="ts">
import { computed, ref } from 'vue';
import { formatDate, formatDateTime } from '@/utils/format';
import { materialAttributeFields } from '@/utils/materialAttributes';
import type { MaterialAttributeSource } from '@/utils/materialAttributes';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import MaterialTooltip from '../modules/material-tooltip.vue';
import InboundTable from './modules/inbound-table.vue';
import MaterialTable from './modules/material-table.vue';
import PrintFiles from './modules/print-files.vue';
import ReturnTable from './modules/return-table.vue';
import WarehouseInbounds from './modules/warehouse-inbounds.vue';
import WarehouseMaterials from './modules/warehouse-materials.vue';
import {
  amountFact,
  batchFacts,
  deliveryLabel,
  headerStatus,
  productLabel,
  sourceFact,
  statusTone,
  supplierLabel
} from './order-summary';
import { useOrderDetail } from './use-order-detail';

const {
  fromInbound,
  taskReceipts,
  order,
  groupNumber,
  groupError,
  loading,
  errorMessage,
  activeTab,
  packaging,
  canRead,
  canReadSheets,
  returnsToGroup,
  load,
  backToList,
  openSheets
} = useOrderDetail();

const tooltip = ref<InstanceType<typeof MaterialTooltip>>();
const returnLabel = computed(() => {
  if (fromInbound.value) return '返回采购入库';
  return returnsToGroup.value ? '返回采购需求' : '返回采购订单';
});
const title = computed(() => (fromInbound.value ? '采购入库详情' : `采购订单 ${order.value?.order_number || '—'}`));
const status = computed(() => {
  const current = order.value;
  if (!current) return undefined;
  if (!taskReceipts.value) return headerStatus(current);
  return { label: current.status_display, tone: statusTone(current.receiving_status || '') };
});

const headline = computed(() => {
  const current = order.value;
  if (!current) return [];
  const delivery = { label: '采购交期', value: deliveryLabel(current) };
  if (taskReceipts.value) return [sourceFact(current), delivery];
  const batch = batchFacts(current, groupNumber.value);
  if (fromInbound.value) {
    return [sourceFact(current), { label: '采购单号', value: current.order_number || '—' }, ...batch, delivery];
  }
  return [sourceFact(current), ...batch, delivery, amountFact(current)];
});

const sourceFacts = computed(() => {
  const current = order.value;
  if (!current) return [];
  const sourceName = current.source_type === 'SAMPLE' ? '打样采购' : '生产订单';
  return [
    { label: taskReceipts.value ? '入库来源' : '采购来源', value: current.source_type_display || sourceName },
    { label: '关联订单', value: current.sales_order_number },
    { label: '产品', value: productLabel(current) }
  ];
});
const purchaseFacts = computed(() => {
  const current = order.value;
  if (!current) return [];
  return [
    { label: '供应商', value: supplierLabel(current) },
    { label: '采购员', value: current.created_by_name },
    { label: '下单日期', value: formatDate(current.created_at) }
  ];
});
const completionFacts = computed(() => {
  const current = order.value;
  if (!current) return [];
  const remark = { label: '完成备注', value: current.completion_remark };
  if (!current.completed_at) return current.completion_remark ? [remark] : [];
  return [
    { label: '采购状态', value: current.status_display },
    { label: '完成人', value: current.completed_by_name },
    { label: '完成时间', value: formatDateTime(current.completed_at) },
    remark
  ];
});

function showAttributes(row: { source: MaterialAttributeSource }, _column: unknown, cell: HTMLElement) {
  tooltip.value?.show(materialAttributeFields(row.source), cell);
}

function hideAttributes() {
  tooltip.value?.hide();
}
</script>

<template>
  <div v-if="!canRead" class="h-full flex-col-center gap-12px" role="status">
    <h1 class="text-15px font-600">无权查看采购明细，请联系管理员开通相应权限。</h1>
    <ElButton @click="backToList">{{ returnLabel }}</ElButton>
  </div>
  <PageState v-else :loading="loading" :error="errorMessage" error-title="采购明细加载失败" @retry="load">
    <section
      v-if="order"
      class="h-full flex-col gap-12px overflow-auto"
      data-testid="purchase-order-detail"
      @scroll.capture="hideAttributes"
    >
      <DetailHeader :title="title" :status="status" :facts="headline">
        <template #actions>
          <ElButton @click="backToList">{{ returnLabel }}</ElButton>
          <ElButton v-if="!fromInbound && canReadSheets && order.status !== 'DRAFT'" @click="openSheets">
            查看采购表
          </ElButton>
        </template>
      </DetailHeader>

      <ElAlert v-if="groupError" class="shrink-0" :title="groupError" type="warning" :closable="false" />

      <details v-if="taskReceipts && order.warnings?.length" class="bom-warnings">
        <summary>有 {{ order.warnings.length }} 条 BOM 明细暂时不能入库，点击查看原因</summary>
        <div v-for="(warning, index) in order.warnings" :key="index">{{ warning }}</div>
      </details>

      <div class="order-facts">
        <PagePanel title="来源"><FactList :facts="sourceFacts" /></PagePanel>
        <PagePanel title="采购"><FactList :facts="purchaseFacts" /></PagePanel>
        <PagePanel v-if="!taskReceipts" title="完成记录">
          <FactList v-if="completionFacts.length" :facts="completionFacts" />
          <p v-else class="text-secondary">暂无完成记录</p>
        </PagePanel>
      </div>

      <section class="border-1 border-line rounded-8px border-solid bg-surface" aria-label="采购明细">
        <ElTabs v-model="activeTab" class="order-tabs" @tab-change="hideAttributes">
          <ElTabPane name="materials" :label="`材料明细 ${order.lines.length}`" lazy>
            <WarehouseMaterials v-if="fromInbound" :order="order" :task-receipts="taskReceipts" />
            <MaterialTable
              v-else
              :order="order"
              @cell-mouse-enter="showAttributes"
              @cell-mouse-leave="hideAttributes"
            />
            <PrintFiles v-if="packaging" :order="order" />
          </ElTabPane>
          <ElTabPane name="inbounds" :label="`入库记录 ${order.inbounds.length}`" lazy>
            <WarehouseInbounds v-if="fromInbound" :order="order" :task-receipts="taskReceipts" />
            <InboundTable v-else :order="order" @cell-mouse-enter="showAttributes" @cell-mouse-leave="hideAttributes" />
          </ElTabPane>
          <ElTabPane name="returns" :label="`退货记录 ${order.returns.length}`" lazy>
            <ReturnTable :order="order" @cell-mouse-enter="showAttributes" @cell-mouse-leave="hideAttributes" />
          </ElTabPane>
        </ElTabs>
      </section>
      <MaterialTooltip ref="tooltip" />
    </section>
    <template #actions>
      <ElButton @click="backToList">{{ returnLabel }}</ElButton>
    </template>
  </PageState>
</template>

<style scoped lang="scss">
.bom-warnings {
  flex: none;
  padding: 10px 16px;
  border: 1px solid var(--erp-color-warning-border);
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-warning);
  background: var(--erp-color-warning-soft);

  summary {
    cursor: pointer;
    font-weight: 500;
  }

  div {
    margin-top: 6px;
    color: var(--erp-color-text-primary);
  }
}

.order-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 12px;
}

.order-tabs {
  :deep(.el-tabs__header) {
    margin: 0;
    padding: 0 16px;
  }
}
</style>
