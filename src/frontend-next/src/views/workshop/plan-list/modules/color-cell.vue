<script setup lang="ts">
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue';
import type { WorkshopPlanTask } from '../../workshopPlanTasks';

/** 首款颜色在上、材质在下；多款时标出还有几款，悬停或聚焦看各款数量 */
defineProps<{ task: WorkshopPlanTask }>();
</script>

<template>
  <ElTooltip
    :trigger="['hover', 'focus']"
    :show-after="250"
    placement="right"
    :fallback-placements="['left', 'bottom', 'top']"
    popper-class="product-details-popper"
  >
    <template #content>
      <ProductDetailsTable :products="task.colorMaterials" color-material-only show-quantity />
    </template>
    <div class="leading-18px" data-colors tabindex="0">
      <div class="flex gap-6px">
        <span class="min-w-0 ellipsis-text">{{ task.colorMaterials[0]!.color }}</span>
        <span v-if="task.members.length > 1" class="shrink-0 text-primary font-600">
          +{{ task.members.length - 1 }}
        </span>
      </div>
      <span class="block ellipsis-text text-12px text-secondary">{{ task.colorMaterials[0]!.material }}</span>
    </div>
  </ElTooltip>
</template>
