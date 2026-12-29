<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { canRemove } from '../../receipt-removal/use-receipt-removal';
import { attributeColumns, receiptLineAttributes } from '../receipt-attributes';
import { batchProduct, detailFacts, detailLines, statusTag } from '../receipt-display';

const props = defineProps<{
  detail: SemiReceiptRecord | null;
  loading: boolean;
  error: string;
  removing: string;
}>();
const emit = defineEmits<{ remove: [row: SemiReceiptRecord] }>();
const visible = defineModel<boolean>({ required: true });

const batchRemovable = computed(() => Boolean(props.detail?.batch_items?.some(canRemove)));
const hasBatches = computed(() => Boolean(props.detail?.batch_items?.length));
const detailTableRows = computed(() =>
  props.detail ? detailLines(props.detail).map(line => ({ line, fields: receiptLineAttributes(line) })) : []
);
const detailAttributeColumns = computed(() => attributeColumns(detailTableRows.value.map(row => row.fields)));
const partLabel = computed(() => (hasBatches.value && props.detail?.plan_category === 'CUTTING' ? '裁片' : '部位'));
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="detail ? `${detail.source_display} · 来源详情` : '入库来源详情'"
    width="80vw"
    :height="560"
    :min-width="760"
    :min-height="440"
    :close-on-click-modal="false"
  >
    <div v-loading="loading" class="min-h-200px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <div v-if="detail" class="flex-col gap-16px">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600">{{ detail.production_order || '—' }}</h2>
          <StatusTag :label="detail.source_display" tone="neutral" />
          <StatusTag v-bind="statusTag(detail)" />
        </div>
        <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="detailFacts(detail)" />

        <section v-if="hasBatches" aria-label="分款明细">
          <h3 class="mb-8px font-600">分款明细</h3>
          <ElTable :data="detail.batch_items" row-key="id" data-testid="receipt-batches">
            <ElTableColumn prop="receipt_number" label="入库单号" min-width="150" show-overflow-tooltip />
            <ElTableColumn prop="product" label="产品" min-width="140" show-overflow-tooltip />
            <ElTableColumn label="产品颜色" min-width="100" show-overflow-tooltip>
              <template #default="{ row }">{{ row.product_color || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="本次入库" min-width="110" align="right" show-overflow-tooltip>
              <template #default="{ row }">{{ batchProduct(row).quantity }}</template>
            </ElTableColumn>
            <template v-if="detail.status !== 'PENDING'">
              <ElTableColumn label="半成品仓" min-width="110" show-overflow-tooltip>
                <template #default="{ row }">{{ row.warehouse || '—' }}</template>
              </ElTableColumn>
              <ElTableColumn label="库区" min-width="90" show-overflow-tooltip>
                <template #default="{ row }">{{ row.zone || '—' }}</template>
              </ElTableColumn>
            </template>
            <ElTableColumn label="备注" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.remark || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn v-if="batchRemovable" label="操作" width="72" fixed="right">
              <template #default="{ row }">
                <ElButton
                  v-if="canRemove(row)"
                  link
                  type="danger"
                  data-testid="remove-receipt"
                  :disabled="Boolean(removing)"
                  @click="emit('remove', row)"
                >
                  删除
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </section>

        <section aria-label="入库明细">
          <h3 class="mb-8px font-600">入库明细</h3>
          <ElTable :data="detailTableRows" data-testid="receipt-lines">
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
            <ElTableColumn
              v-for="column in detailAttributeColumns"
              :key="column.key"
              :label="column.label"
              min-width="100"
            >
              <template #default="{ row }">{{ row.fields.get(column.key)?.value || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="加工阶段" min-width="96">
              <template #default="{ row }">{{ row.line.stage }}</template>
            </ElTableColumn>
            <ElTableColumn label="数量" min-width="110" align="right">
              <template #default="{ row }">{{ formatQuantity(row.line.quantity, row.line.unit) }}</template>
            </ElTableColumn>
          </ElTable>
        </section>

        <p v-if="!hasBatches" class="whitespace-pre-wrap">
          <span class="text-secondary">备注：</span>
          {{ detail.source_detail?.remark || detail.remark || '—' }}
        </p>
      </div>
    </div>
    <template #footer>
      <ElButton
        v-if="detail && !hasBatches && canRemove(detail)"
        type="danger"
        plain
        data-testid="remove-receipt"
        :disabled="Boolean(removing)"
        @click="emit('remove', detail)"
      >
        删除
      </ElButton>
      <ElButton @click="visible = false">关闭</ElButton>
    </template>
  </AppWindowDialog>
</template>
