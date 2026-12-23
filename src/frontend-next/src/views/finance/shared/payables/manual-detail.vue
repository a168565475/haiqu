<script setup lang="ts">
import { computed } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactGrid from '../fact-grid.vue';
import { manualStatusTag } from './manual-labels';
import PayableReconciliation from './payable-reconciliation.vue';
import { useManualDetail } from './use-manual-detail';

/** 手录应付详情：核价、确认，以及和仓库收货核对 */
const props = defineProps<{ id: string; canChange: boolean; canConfirm: boolean }>();
const emit = defineEmits<{ close: []; changed: [] }>();

const { detail, priceLines, priceDirty, loadingDetail, saving, error, draft, reload, update, priceChanged } =
  useManualDetail(
    () => props.id,
    () => emit('changed')
  );
useUnsavedChanges(() => (priceDirty.value ? priceLines.value : null));

const editable = computed(() => draft.value && props.canChange);
const facts = computed(() => {
  const value = detail.value;
  if (!value) return [];
  return [
    { label: '应付', value: value.amount ?? '待核价' },
    { label: '已付', value: value.paid_amount ?? '0.00' },
    { label: '剩余', value: value.remaining_amount ?? value.amount },
    { label: '到期月份', value: value.due_month?.slice(0, 7) },
    { label: '收货日期', value: value.business_date },
    { label: '原单号', value: value.document_number },
    { label: '经办', value: value.recorded_by_name },
    ...(value.confirmed_by_name ? [{ label: '确认', value: value.confirmed_by_name }] : []),
    ...(value.note ? [{ label: '备注', value: value.note, wide: true }] : [])
  ];
});

function close() {
  if (!saving.value) emit('close');
}

async function reconciled() {
  emit('changed');
  await reload();
}
</script>

<template>
  <AppWindowDialog
    :model-value="Boolean(id)"
    title="手录应付详情"
    :width="1120"
    :auto-max-height-ratio="0.94"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="close"
  >
    <div v-loading="loadingDetail" class="min-h-120px flex-col gap-14px">
      <ElAlert v-if="error" type="error" :closable="false" :title="error" show-icon>
        <ElButton link type="primary" :disabled="saving" @click="reload">重新读取</ElButton>
      </ElAlert>
      <template v-if="detail">
        <header class="flex-y-center gap-12px">
          <h2 class="text-16px font-600">{{ detail.party_name }}</h2>
          <span class="text-secondary">{{ detail.number }}</span>
          <StatusTag v-bind="manualStatusTag(detail)" />
        </header>
        <FactGrid :facts="facts" />
        <ElTable :data="detail.lines" row-key="id">
          <ElTableColumn prop="task_number" label="生产任务单号" min-width="130" show-overflow-tooltip />
          <ElTableColumn prop="item_name" label="品名" min-width="140" show-overflow-tooltip />
          <ElTableColumn prop="specification" label="规格" min-width="140" show-overflow-tooltip />
          <ElTableColumn prop="quantity" label="数量" align="right" width="110" />
          <ElTableColumn prop="unit" label="单位" width="70" />
          <ElTableColumn label="单价" align="right" width="136">
            <template #default="{ row, $index }">
              <ElInput
                v-if="editable && priceLines[$index]"
                v-model="priceLines[$index].unit_price"
                class="max-w-112px"
                :disabled="saving"
                inputmode="decimal"
                aria-label="核定单价"
                @input="priceChanged($index)"
              />
              <span v-else>{{ row.unit_price ?? '—' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="金额（元）" align="right" width="136">
            <template #default="{ row, $index }">
              <ElInput
                v-if="editable && priceLines[$index]"
                v-model="priceLines[$index].amount"
                class="max-w-112px"
                :disabled="saving"
                inputmode="decimal"
                aria-label="核定金额"
                @input="priceDirty = true"
              />
              <span v-else>{{ row.amount ?? '—' }}</span>
            </template>
          </ElTableColumn>
        </ElTable>
        <h3 class="text-14px font-600">仓库收货核对</h3>
        <PayableReconciliation :id="detail.id" source="manual" @changed="reconciled" />
      </template>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="close">关闭</ElButton>
      <ElButton v-if="editable" :disabled="!priceDirty" :loading="saving" @click="update('pricing')">保存核价</ElButton>
      <ElButton
        v-if="draft && canConfirm"
        type="primary"
        :disabled="priceDirty || detail?.amount == null"
        :loading="saving"
        @click="update('confirm')"
      >
        确认应付
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
