<script setup lang="ts">
import { computed } from 'vue';
import type { StatusTone } from '@/components/list/status-tone';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import type { PurchaseOrderStatus } from '@/types/purchaseOrder';
import PurchaseSetPricingDialog from '../PurchaseSetPricingDialog.vue';
import LineTable from './modules/line-table.vue';
import { canSkipLines } from './order-draft';
import { productColor } from './order-line';
import { useOrderConfirm } from './use-order-confirm';

const {
  canEdit,
  loading,
  saving,
  confirming,
  loadError,
  order,
  options,
  optionsLoading,
  optionsReady,
  optionsError,
  supplierCount,
  totalAmount,
  canSave,
  canConfirm,
  canReturnToGroup,
  backToList,
  loadOptions,
  load,
  saveChanges,
  confirmAndContinue,
  editingSetId,
  defaultSetQuantity,
  setCandidates,
  setSource,
  openSet,
  saveSet
} = useOrderConfirm();

const statusTone: Record<PurchaseOrderStatus, StatusTone> = {
  DRAFT: 'neutral',
  SUBMITTED: 'active',
  PURCHASING: 'active',
  COMPLETED: 'done'
};
const status = computed(() =>
  order.value ? { label: order.value.status_display, tone: statusTone[order.value.status] } : undefined
);
const suppliers = computed(() => options.value?.suppliers || []);
const backText = computed(() => (canReturnToGroup.value ? '返回采购需求' : '返回列表'));

const lineNote = computed(() => {
  if (!order.value) return '';
  const skipHint = canSkipLines(order.value) ? '；数量或单价填 0 表示本批不买' : '';
  return `${order.value.lines.length} 项，请核对供应商、交期、数量及单价${skipHint}`;
});

const facts = computed(() => {
  const current = order.value;
  if (!current) return [];
  const sample = current.source_type === 'SAMPLE';
  const [product, ...others] = current.product_summary;
  return [
    {
      label: sample ? '打样单号' : '生产任务单号',
      value: (sample ? current.source_number : current.production_task_number) || '—'
    },
    ...(product
      ? [
          { label: '产品', value: `${product.product_name || '—'}${others.length ? ` 等${others.length + 1}款` : ''}` },
          { label: '规格', value: product.specification || '—' },
          { label: '颜色', value: productColor(product) }
        ]
      : [])
  ];
});
</script>

<template>
  <PageState :loading="loading" :error="loadError" error-title="采购订单加载失败" @retry="load">
    <section v-if="order" class="h-full flex-col" aria-label="确认采购订单">
      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
        <DetailHeader :title="`确认采购订单 ${order.order_number}`" :status="status" :facts="facts">
          <template #actions>
            <ElButton @click="backToList">{{ backText }}</ElButton>
          </template>
        </DetailHeader>
        <ElAlert v-if="optionsError" type="error" :title="optionsError" :closable="false" show-icon>
          <ElButton link type="primary" @click="loadOptions">重试供应商</ElButton>
        </ElAlert>
        <PagePanel title="采购明细" :note="lineNote" flush>
          <template #actions>
            <template v-if="order.purchase_group_id">
              <span class="text-secondary">第 {{ order.batch_number }} 批</span>
              <ElRadioGroup
                v-if="order.status === 'DRAFT'"
                v-model="order.batch_type"
                :disabled="!canEdit || saving || confirming"
                aria-label="编辑批次类型"
              >
                <ElRadio value="NORMAL">正常采购</ElRadio>
                <ElRadio value="SUPPLEMENT">补料</ElRadio>
              </ElRadioGroup>
              <span v-else>{{ order.batch_type === 'SUPPLEMENT' ? '补料' : '正常采购' }}</span>
            </template>
          </template>
          <LineTable
            :order="order"
            :suppliers="suppliers"
            :suppliers-loading="optionsLoading"
            :suppliers-ready="optionsReady"
            :can-edit="canEdit"
            @edit-set="openSet"
          />
        </PagePanel>
      </div>

      <FormActions
        :submit-text="order.status === 'DRAFT' ? '确认采购' : '保存并继续'"
        :submitting="confirming"
        :disabled="!canConfirm"
        @cancel="backToList"
        @submit="confirmAndContinue"
      >
        <span class="mr-auto text-secondary">已选供应商 {{ supplierCount }} 家</span>
        <span class="text-secondary">采购总金额</span>
        <strong class="mr-12px text-18px font-600" data-testid="confirm-total">{{ totalAmount }}</strong>
        <ElButton :loading="saving" :disabled="!canSave" @click="saveChanges()">保存修改</ElButton>
      </FormActions>
    </section>
    <PurchaseSetPricingDialog
      v-if="setSource"
      :key="editingSetId"
      :source="setSource"
      :lines="setCandidates"
      :suppliers="suppliers"
      :default-quantity="defaultSetQuantity || ''"
      @close="editingSetId = ''"
      @apply="saveSet"
    />
    <template #actions>
      <ElButton @click="backToList">返回列表</ElButton>
    </template>
  </PageState>
</template>
