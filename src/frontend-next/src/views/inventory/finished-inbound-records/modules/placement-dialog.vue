<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import { quantity } from '@/views/workshop/finished-receipts/finished-display';
import FinishedPlacementFields from '../../FinishedPlacementFields.vue';
import type { PlacementState } from '../use-placement';
import BatchTable from './batch-table.vue';

const props = defineProps<{ state: PlacementState; readOnly: boolean; canConfirm: boolean }>();
const emit = defineEmits<{ show: [id: string] }>();
const {
  placementVisible,
  placementTarget,
  placementOptions,
  placementLoading,
  placementError,
  placement,
  batchRows,
  batchViewOnly,
  placementReady,
  confirming,
  deleting,
  confirmPlacement,
  remove
} = props.state;

const batch = computed(() => batchRows.value.length > 0);
const busy = computed(() => Boolean(confirming.value));
const facts = computed(() => {
  const target = placementTarget.value;
  if (!target) return [];
  return [
    { label: target.source_type === 'OFF_TASK' ? '原单号' : '生产任务单号', value: target.task_number_snapshot },
    { label: '产品', value: target.product_name_snapshot },
    { label: '本次数量', value: quantity(target) },
    { label: '日期', value: target.receipt_date }
  ];
});
</script>

<template>
  <AppWindowDialog
    v-model="placementVisible"
    :title="batchViewOnly ? '成品入库 · 来源详情' : '确认成品入库'"
    :width="batch ? '80vw' : 680"
    :height="batch ? 560 : 420"
    destroy-on-close
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
  >
    <div v-if="placementTarget" v-loading="placementLoading" class="flex-col gap-16px">
      <FactList class="grid-cols-2 grid! gap-x-24px!" :facts="facts" :label-width="92" data-testid="placement-facts" />
      <ElAlert v-if="placementError" :title="placementError" type="error" :closable="false" />
      <ElForm label-position="top" :disabled="busy || Boolean(deleting)" data-testid="placement-form">
        <section v-if="!batchViewOnly" class="mb-16px" :aria-label="batch ? '统一设置' : '入库位置'">
          <h3 class="mb-8px font-600">{{ batch ? '统一设置' : '入库位置' }}</h3>
          <FinishedPlacementFields :inline="batch" :placement="placement" :options="placementOptions" />
        </section>
        <section v-if="batch" :aria-label="batchViewOnly ? '分款明细' : '分款入库'">
          <h3 class="mb-8px font-600">{{ batchViewOnly ? '分款明细' : '分款入库' }}</h3>
          <BatchTable :state="state" :read-only="readOnly" @show="emit('show', $event)" @remove="remove" />
        </section>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="busy" @click="placementVisible = false">{{ batchViewOnly ? '关闭' : '取消' }}</ElButton>
      <ElButton
        v-if="!batchViewOnly && canConfirm"
        type="primary"
        data-testid="submit-placement"
        :loading="busy"
        :disabled="!placementReady || placementLoading || Boolean(deleting)"
        @click="confirmPlacement"
      >
        确认入库
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
