<script setup lang="ts">
import { sumQuantities } from '../../packagingPurchaseRows';
import type { PackagingLine } from '../../packagingPurchaseRows';
import type { PackagingRow } from '../packaging-lines';

/** 实际采购数量：一张任务单直接填，多张任务单显示合计、点开分别填 */
defineProps<{
  row: PackagingRow;
  editable: boolean;
  taskQuantity: (members: PackagingLine[]) => string;
}>();
const emit = defineEmits<{ change: [members: PackagingLine[], value: string] }>();

const total = (members: PackagingLine[]) =>
  sumQuantities(members.map(member => member.actual_purchase_quantity || '0')) || '';
</script>

<template>
  <ElInput
    v-if="row.tasks.length === 1"
    :model-value="taskQuantity(row.members)"
    inputmode="decimal"
    maxlength="24"
    aria-label="实际采购数量"
    placeholder="本批采购数量"
    :disabled="!editable"
    @update:model-value="emit('change', row.members, $event)"
  />
  <template v-else>
    <ElInput :model-value="total(row.members)" readonly aria-label="实际采购数量" />
    <ElPopover trigger="click" :width="290" placement="bottom">
      <template #reference>
        <ElButton link type="primary" size="small" :disabled="!editable">按任务分批</ElButton>
      </template>
      <label v-for="task in row.tasks" :key="task.id" class="my-4px flex-y-center gap-8px">
        <span class="min-w-0 flex-1 break-words">{{ task.number }}</span>
        <ElInput
          class="w-110px!"
          :model-value="taskQuantity(task.members)"
          :aria-label="`${task.number} 本批采购数量`"
          inputmode="decimal"
          maxlength="24"
          @update:model-value="emit('change', task.members, $event)"
        />
      </label>
    </ElPopover>
  </template>
</template>
