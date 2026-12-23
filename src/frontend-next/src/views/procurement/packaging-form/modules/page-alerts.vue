<script setup lang="ts">
import type { PackagingPurchaseSourcesPage, PurchaseGroup } from '@/types/purchaseGroup';

/** 报错、没带进来的产品、不能继续采购的需求 */
defineProps<{
  error: string;
  unavailableProducts: PackagingPurchaseSourcesPage['unavailable_products'];
  blockedGroups: PurchaseGroup[];
  taskNumber: (taskId: string) => string;
}>();

function blockedReason(group: PurchaseGroup) {
  if (group.combined_into_group_id) return '采购需求已合并';
  return group.manual_completed_at ? '包材采购已完成' : '包材采购来源待核对';
}
</script>

<template>
  <ElAlert v-if="error" type="error" show-icon :closable="false" :title="error" />
  <ElAlert
    v-for="item in unavailableProducts"
    :key="`${item.production_task_id}:${item.product_line_number}`"
    type="warning"
    show-icon
    :closable="false"
    :title="`${taskNumber(item.production_task_id)} 第 ${item.product_line_number} 款 ${item.product_name} 未带入本次 BOM。${item.reason}`"
  />
  <ElAlert
    v-for="group in blockedGroups"
    :key="group.id"
    type="warning"
    show-icon
    :closable="false"
    :title="`${group.production_task_number_snapshot} · ${blockedReason(group)}`"
  >
    <RouterLink
      v-if="group.combined_into_group_id"
      class="text-primary"
      :to="{ name: 'packaging-purchase-detail', params: { id: group.combined_into_group_id } }"
    >
      查看合并后的需求
    </RouterLink>
  </ElAlert>
</template>
