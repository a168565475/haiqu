<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import PayableReconciliation from '../../shared/payables/payable-reconciliation.vue';
import { displayCents } from '../../statementAmounts';
import { formatAmount } from '../payable-display';
import type { PayableSelection } from '../use-payable-selection';
import SelectionTable from './selection-table.vue';

/** 所选应付明细：按供应商分块核价，保存后在同一窗口确认应付 */
const props = defineProps<{ selection: PayableSelection }>();
const {
  selectionDialog,
  selectionErrors,
  selectionLoading,
  selectionSaving,
  selectionSupplierGroups,
  selectionNeedsReview,
  selectionHasChanges,
  selectionAwaitingConfirmation,
  confirmableSelection,
  openingNotice,
  reconciliationDocuments,
  closeSelection,
  saveSelection,
  confirmSelection
} = props.selection;
const reconciliationId = ref('');
</script>

<template>
  <AppWindowDialog
    v-model="selectionDialog"
    title="所选采购应付明细"
    fullscreen
    edge-to-edge
    :minimizable="false"
    :before-close="closeSelection"
  >
    <div v-loading="selectionLoading" class="min-h-240px flex-col gap-16px p-16px">
      <ElAlert v-if="selectionErrors.length" type="error" :closable="false" :title="selectionErrors.join('；')" />
      <ElAlert v-if="openingNotice" type="info" :closable="false" :title="openingNotice" />
      <div v-if="reconciliationDocuments.length" class="flex flex-wrap items-center gap-x-16px gap-y-4px">
        <span class="text-secondary">核对财务手录</span>
        <ElButton
          v-for="[id, number] in reconciliationDocuments"
          :key="id"
          class="!ml-0"
          link
          type="primary"
          :disabled="selectionSaving"
          @click="reconciliationId = id"
        >
          {{ number }}
        </ElButton>
      </div>
      <section
        v-for="group in selectionSupplierGroups"
        :key="group.key"
        class="selection-supplier flex-col gap-8px"
        :aria-label="group.name"
      >
        <h3 class="text-14px font-600">{{ group.name }}</h3>
        <SelectionTable :rows="group.rows" :selection="selection" />
        <div class="selection-supplier-total flex items-baseline justify-end gap-12px">
          <template v-if="group.totals.length">
            <span class="text-secondary">{{ group.pending ? '已知金额合计' : '合计金额' }}</span>
            <strong v-for="amount in group.totals" :key="amount.currency" class="text-16px font-600 tabular-nums">
              {{ formatAmount(displayCents(amount.cents), amount.currency) }}{{ amount.reference ? '（含参考）' : '' }}
            </strong>
            <span v-if="group.pending" class="text-warning">{{ group.pending }} 项金额待定</span>
          </template>
          <span v-else class="text-secondary">合计金额待定</span>
        </div>
      </section>
      <ElEmpty
        v-if="!selectionLoading && !selectionSupplierGroups.length && !selectionErrors.length"
        description="暂无采购应付明细"
      />
    </div>
    <template #footer>
      <ElButton :disabled="selectionSaving" @click="closeSelection">关闭</ElButton>
      <ElButton
        v-if="selectionNeedsReview || selectionHasChanges"
        :type="selectionAwaitingConfirmation.length ? undefined : 'primary'"
        :loading="selectionSaving"
        :disabled="selectionLoading || !selectionHasChanges"
        @click="saveSelection"
      >
        {{ selectionNeedsReview ? '核对完成' : '保存修改' }}
      </ElButton>
      <ElButton
        v-if="selectionAwaitingConfirmation.length"
        type="primary"
        :loading="selectionSaving"
        :disabled="selectionLoading || !confirmableSelection.length"
        @click="confirmSelection"
      >
        确认应付
      </ElButton>
    </template>
  </AppWindowDialog>
  <AppWindowDialog
    :model-value="Boolean(reconciliationId)"
    title="核对财务手录"
    :width="980"
    :min-width="280"
    :minimizable="false"
    @update:model-value="reconciliationId = ''"
  >
    <PayableReconciliation v-if="reconciliationId" :id="reconciliationId" source="warehouse" />
  </AppWindowDialog>
</template>
