<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue';
import ProductListSummary from '@/components/common/ProductListSummary.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { MaterialIssueProduct } from '@/types/materialIssue';

/** 本次领料的产品：图片、名称、颜色、订单数量各占一格；整单多款时悬停看明细 */
const props = defineProps<{ products: MaterialIssueProduct[]; imageUrl: string }>();

const first = computed(() => props.products[0]);
const names = computed(() => [...new Set(props.products.map(item => item.product_name || '—'))]);
const numbers = computed(() => [...new Set(props.products.map(item => item.product_number).filter(Boolean))]);
const details = computed(() =>
  props.products.map(item => ({
    name: [item.product_number, item.product_name].filter(Boolean).join('　'),
    specification: item.specification_display ?? item.specification,
    color: item.color,
    material: item.material || '',
    quantity: formatQuantity(item.quantity, item.unit)
  }))
);

/** 单位不同的分别合计；有一款没有数量就不显示合计 */
const orderQuantity = computed(() => {
  if (props.products.some(item => !item.quantity)) return '—';
  const totals = new Map<string, number>();
  props.products.forEach(item => {
    const unit = item.unit || '';
    totals.set(unit, (totals.get(unit) || 0) + Number(item.quantity));
  });
  return Array.from(totals, ([unit, count]) => `${count.toLocaleString('zh-CN')} ${unit}`.trim()).join(' / ');
});

const summary = (values: string[]) => (values.length > 1 ? `${values[0]} +${values.length - 1}` : values[0]);
</script>

<template>
  <div v-if="first" class="product-preview">
    <ProductImage :src="imageUrl" :name="first.product_name" large />
    <dl>
      <div>
        <dt>产品</dt>
        <dd>
          <strong class="block font-500">{{ summary(names) }}</strong>
          <span v-if="numbers.length" class="block text-12px text-secondary">{{ summary(numbers) }}</span>
        </dd>
      </div>
      <div>
        <dt>颜色</dt>
        <dd>
          <ElTooltip
            v-if="products.length > 1"
            :trigger="['hover', 'focus']"
            :show-after="250"
            placement="bottom"
            popper-class="product-details-popper"
          >
            <template #content><ProductDetailsTable :products="details" show-quantity /></template>
            <ProductListSummary :label="first.color || '—'" :count="products.length" tabindex="0" />
          </ElTooltip>
          <template v-else>{{ first.color || '—' }}</template>
        </dd>
      </div>
      <div>
        <dt>订单数量</dt>
        <dd>{{ orderQuantity }}</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.product-preview {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;

  :deep(.product-image.large) {
    width: 56px;
    height: 56px;

    img {
      width: 52px;
      height: 52px;
    }
  }

  :deep(.product-list-summary) {
    width: auto;
    font-size: 13px;
  }

  dl {
    display: flex;
    min-width: 0;
    gap: 8px 24px;
  }

  dl > div {
    min-width: 0;
    max-width: 220px;
  }

  dt {
    color: var(--erp-color-text-secondary);
    line-height: 22px;
    white-space: nowrap;
  }

  dd {
    line-height: 20px;
    overflow-wrap: anywhere;
  }
}
</style>
