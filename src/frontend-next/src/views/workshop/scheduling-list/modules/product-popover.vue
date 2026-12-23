<script setup lang="ts">
import { computed } from 'vue';
import { scheduleProductImageUrl } from '@/api/productionScheduling';
import { scheduleProductSummary } from '@/utils/scheduleListDisplay';
import productImagePlaceholder from '@/assets/productionScheduling/product-image-placeholder.png';
import ProtectedImage from '@/components/common/ProtectedImage.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { ProductionSchedule } from '@/types/productionScheduling';

/** 列表只写首款名称、另有几款和总数量，悬停或聚焦看每一款 */
const props = defineProps<{ schedule: ProductionSchedule }>();

const products = computed(() =>
  props.schedule.products.map(
    ({ id, product, image_file_id: fileId, planned_quantity: quantity, unit_name: unit }) => ({
      id,
      image: fileId ? scheduleProductImageUrl(props.schedule.production_task_id, fileId) : productImagePlaceholder,
      name: product.product_name || '未命名产品',
      number: product.item_number || product.product_number || '—',
      color: product.color_name || '—',
      material: product.material || '—',
      specification: product.specification_display || product.specification || '—',
      quantity: `${quantity} ${unit}`
    })
  )
);
/** 款数已经写在名称后面（+1），第二行只留数量 */
const summary = computed(() => scheduleProductSummary(props.schedule.products).replace(/^\d+ 项产品 · /, ''));

function useProductImageFallback(event: Event) {
  const image = event.currentTarget as HTMLImageElement;
  if (image.dataset.fallbackApplied === 'true') return;
  image.dataset.fallbackApplied = 'true';
  image.src = productImagePlaceholder;
}
</script>

<template>
  <ElPopover
    :trigger="['hover', 'focus']"
    placement="bottom-start"
    :width="640"
    :show-after="120"
    :hide-after="120"
    :persistent="false"
    :disabled="!products.length"
  >
    <template #reference>
      <button type="button" class="product-summary" data-products>
        <span class="flex gap-6px">
          <span class="min-w-0 ellipsis-text">{{ products[0]?.name ?? '—' }}</span>
          <span v-if="products.length > 1" class="shrink-0 text-primary font-600">+{{ products.length - 1 }}</span>
        </span>
        <span class="block ellipsis-text text-12px text-secondary">{{ summary }}</span>
      </button>
    </template>
    <ElTable :data="products" row-key="id" max-height="360" size="small">
      <ElTableColumn label="图片" width="60">
        <template #default="{ row }">
          <ProtectedImage
            class="block h-44px w-36px object-contain"
            :src="row.image"
            :alt="`${row.name}图片`"
            @error="useProductImageFallback"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="140">
        <template #default="{ row }"><TitleCell :title="row.name" :note="row.number" /></template>
      </ElTableColumn>
      <ElTableColumn prop="color" label="颜色" min-width="84" />
      <ElTableColumn prop="material" label="材质" min-width="84" />
      <ElTableColumn prop="specification" label="规格" min-width="110" />
      <ElTableColumn prop="quantity" label="排产数量" width="92" align="right" />
    </ElTable>
  </ElPopover>
</template>

<style scoped lang="scss">
.product-summary {
  display: block;
  width: 100%;
  padding: 0;
  color: inherit;
  line-height: 18px;
  text-align: left;
  background: transparent;

  &:focus-visible {
    border-radius: var(--erp-radius-tag);
    outline: 2px solid var(--erp-color-focus);
    outline-offset: 2px;
  }
}
</style>
