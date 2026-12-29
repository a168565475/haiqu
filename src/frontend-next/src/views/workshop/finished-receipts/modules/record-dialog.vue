<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { canRemove } from '../../receipt-removal/use-receipt-removal';
import { packagingFacts, receivedSummary, recordFacts, statusTag } from '../finished-display';

defineProps<{
  detail?: FinishedRecord;
  loading: boolean;
  error: string;
  /** 正在删的单号；不传就没有删除按钮，仓库页面有自己的删除 */
  removing?: string;
}>();
const emit = defineEmits<{ remove: [row: FinishedRecord] }>();
const visible = defineModel<boolean>({ required: true });
</script>

<template>
  <AppWindowDialog v-model="visible" title="成品入库 · 来源详情" :width="1080" :height="520" destroy-on-close>
    <div v-loading="loading" class="min-h-200px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <div v-if="detail" class="flex-col gap-16px">
        <div class="flex-y-center gap-12px">
          <h2 class="text-16px font-600" data-testid="record-title">
            {{ detail.task_number_snapshot || detail.receipt_number }}
          </h2>
          <StatusTag v-if="detail.source_type_display" :label="detail.source_type_display" tone="neutral" />
          <StatusTag v-bind="statusTag(detail)" />
        </div>
        <FactList
          class="grid-cols-3 grid! gap-x-24px!"
          :facts="recordFacts(detail)"
          :label-width="92"
          data-testid="record-facts"
        />
        <section aria-label="成品明细">
          <h3 class="mb-8px font-600">成品明细</h3>
          <ElTable :data="[detail]">
            <ElTableColumn label="货号" min-width="110" show-overflow-tooltip>
              <template #default="{ row }">{{ row.item_number_snapshot || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="产品编码" min-width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.product_code_snapshot || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="品名" prop="product_name_snapshot" min-width="150" show-overflow-tooltip />
            <ElTableColumn label="规格" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.specification_snapshot || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="颜色" min-width="100" show-overflow-tooltip>
              <template #default="{ row }">{{ row.actual_color || '—' }}</template>
            </ElTableColumn>
            <ElTableColumn label="数量" min-width="100" align="right">
              <template #default="{ row }">{{ formatQuantity(row.received_quantity, row.unit_name) }}</template>
            </ElTableColumn>
          </ElTable>
        </section>
        <FactList
          class="grid-cols-4 grid! gap-x-24px!"
          :facts="packagingFacts(detail)"
          :label-width="56"
          data-testid="packaging-facts"
        />
        <p v-if="receivedSummary(detail)" class="text-secondary" data-testid="received-summary">
          {{ receivedSummary(detail) }}
        </p>
      </div>
    </div>
    <template #footer>
      <ElButton
        v-if="removing !== undefined && detail && canRemove(detail)"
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
