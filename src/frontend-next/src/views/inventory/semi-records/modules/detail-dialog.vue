<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import { attributeColumns, receiptLineAttributes } from '@/views/workshop/semi-receipts/receipt-attributes';
import { detailLines } from '@/views/workshop/semi-receipts/receipt-display';
import OutboundDocumentLines from '../../OutboundDocumentLines.vue';
import { outsourcingFacts, recordFacts, recordStatus } from '../record-display';
import type { useRecordDetail } from '../use-record-detail';
import BatchTable from './batch-table.vue';
import PlacementFields from './placement-fields.vue';

const props = defineProps<{ state: ReturnType<typeof useRecordDetail>; outgoing: boolean; canConfirm: boolean }>();
const { visible, detail, detailLoading, detailError, confirming, deleting, placement, confirm, remove } = props.state;

const hasBatches = computed(() => Boolean(detail.value?.batch_items?.length));
const tableRows = computed(() =>
  detail.value ? detailLines(detail.value).map(line => ({ line, fields: receiptLineAttributes(line) })) : []
);
const columns = computed(() => attributeColumns(tableRows.value.map(row => row.fields)));
const partLabel = computed(() => (hasBatches.value && detail.value?.plan_category === 'CUTTING' ? '裁片' : '部位'));
const facts = computed(() =>
  detail.value
    ? recordFacts(detail.value, { outgoing: props.outgoing, placing: placement.warehousePlacement.value })
    : []
);
const returnFacts = computed(() => (detail.value ? outsourcingFacts(detail.value) : []));
const stockFacts = computed(() => {
  const source = detail.value?.source_detail;
  if (!props.outgoing || source?.before_quantity === null || source?.before_quantity === undefined) return [];
  return [
    { label: '出库前库存', value: source.before_quantity },
    { label: '出库后库存', value: source.after_quantity }
  ];
});
const title = computed(() => {
  if (detail.value) return `${detail.value.source_display} · 来源详情`;
  return props.outgoing ? '出库来源详情' : '入库来源详情';
});
const busy = computed(() => Boolean(confirming.value || deleting.value));
const confirmable = computed(() => !props.outgoing && props.canConfirm && detail.value?.status === 'PENDING');
const confirmDisabled = computed(
  () => !detail.value?.etag || busy.value || (placement.warehousePlacement.value && !placement.hasSelectedZone.value)
);
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="title"
    width="80vw"
    :height="620"
    :min-width="760"
    :min-height="440"
    :close-on-click-modal="false"
  >
    <div v-loading="detailLoading" class="min-h-200px flex-col gap-16px">
      <ElAlert v-if="detailError" :title="detailError" type="error" :closable="false" />
      <template v-if="detail">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600">{{ detail.production_order || '—' }}</h2>
          <StatusTag :label="detail.source_display" tone="neutral" />
          <StatusTag v-bind="recordStatus(detail, outgoing)" />
        </div>
        <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="facts" :label-width="84" data-testid="record-facts" />

        <PlacementFields
          v-if="placement.warehousePlacement.value"
          :placement="placement"
          :batch="hasBatches"
          :disabled="Boolean(confirming)"
        />

        <BatchTable
          v-if="hasBatches"
          :detail="detail"
          :placement="placement"
          :confirming="Boolean(confirming)"
          :busy="busy"
          @remove="remove"
        />

        <section v-if="returnFacts.length" aria-label="外发回货">
          <h3 class="mb-8px font-600">{{ detail.source_detail?.is_plan ? '委外总单入库' : '外发回货' }}</h3>
          <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="returnFacts" data-testid="return-facts" />
        </section>

        <OutboundDocumentLines v-if="detail.outbound" :document="detail.outbound" />
        <section v-else :aria-label="outgoing ? '出库明细' : '入库明细'">
          <h3 class="mb-8px font-600">{{ outgoing ? '出库明细' : '入库明细' }}</h3>
          <ElTable :data="tableRows" data-testid="receipt-lines">
            <template v-if="hasBatches">
              <ElTableColumn label="产品" min-width="130" show-overflow-tooltip>
                <template #default="{ row }">{{ row.line.product || '—' }}</template>
              </ElTableColumn>
              <ElTableColumn label="产品颜色" min-width="96" show-overflow-tooltip>
                <template #default="{ row }">{{ row.line.product_color || '—' }}</template>
              </ElTableColumn>
            </template>
            <ElTableColumn :label="partLabel" min-width="120">
              <template #default="{ row }">
                <ProcessingMaterialDetails :materials="row.line">
                  {{ row.line.attributes.part_name }}
                </ProcessingMaterialDetails>
              </template>
            </ElTableColumn>
            <ElTableColumn v-for="column in columns" :key="column.key" :label="column.label" min-width="100">
              <template #default="{ row }">{{ row.fields.get(column.key)?.value || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="加工阶段" min-width="96">
              <template #default="{ row }">{{ row.line.stage || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="数量" min-width="110" align="right">
              <template #default="{ row }">{{ formatQuantity(row.line.quantity, row.line.unit) }}</template>
            </ElTableColumn>
          </ElTable>
        </section>
        <FactList
          v-if="stockFacts.length"
          class="grid-cols-3 grid! gap-x-24px!"
          :facts="stockFacts"
          :label-width="84"
        />

        <p v-if="!hasBatches" class="whitespace-pre-wrap">
          <span class="text-secondary">备注：</span>
          {{ detail.source_detail?.remark || detail.remark || '—' }}
        </p>
      </template>
    </div>
    <template #footer>
      <ElButton @click="visible = false">关闭</ElButton>
      <ElButton
        v-if="confirmable && detail"
        type="primary"
        data-testid="confirm-receipt-in-detail"
        :loading="confirming === detail.id"
        :disabled="confirmDisabled"
        @click="confirm(detail)"
      >
        确认入库
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
