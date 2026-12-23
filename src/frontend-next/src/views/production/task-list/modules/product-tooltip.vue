<script setup lang="ts">
import { ref } from 'vue';
import type { TooltipInstance } from 'element-plus';
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue';
import type { ProductionTaskListItem } from '@/types/productionTask';
import { productDetailRows } from '../../productionTaskDisplay';

/** 整张表共用一个产品明细浮层，悬停行或聚焦产品时贴着产品列显示 */
const tooltip = ref<TooltipInstance>();
const anchor = ref<HTMLElement>();
const products = ref<ReturnType<typeof productDetailRows>>([]);

function show(row: ProductionTaskListItem, cell: HTMLElement) {
  anchor.value = cell.closest('tr')?.querySelector<HTMLElement>('.product-cell') ?? undefined;
  products.value = productDetailRows(row.products);
  if (anchor.value && products.value.length) tooltip.value?.onOpen();
  else tooltip.value?.onClose();
}

function hide() {
  tooltip.value?.onClose();
}

defineExpose({ show, hide });
</script>

<template>
  <ElTooltip
    ref="tooltip"
    virtual-triggering
    :virtual-ref="anchor"
    :disabled="!products.length"
    :hide-after="200"
    placement="right"
    :fallback-placements="['left', 'bottom', 'top']"
    popper-class="product-details-popper"
  >
    <template #content><ProductDetailsTable :products="products" /></template>
  </ElTooltip>
</template>
