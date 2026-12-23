<script setup lang="ts">
import { computed } from 'vue';
import { productionTaskBusinessFileUrl } from '@/api/productionTasks';
import { formatAmount, formatQuantity } from '@/utils/format';
import FactList from '@/components/page/fact-list.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { ProductionTask, ProductionTaskProduct } from '@/types/productionTask';
import { productColor, productSpecification, productTitle, productUnit } from '../../task-labels';

const props = defineProps<{ task: ProductionTask; emptyText: string }>();

const asProduct = (row: unknown) => row as ProductionTaskProduct;
/** 有包装要求、备注或附图的产品默认展开，不用逐个点开才知道有没有要求 */
const expanded = computed(() =>
  props.task.products
    .filter(item => item.packaging_method || item.special_requirements || (item.images?.length ?? 0) > 1)
    .map(item => item.id)
);
const imageUrl = (imageId: string) => productionTaskBusinessFileUrl(props.task.id, imageId);
</script>

<template>
  <ElTable :data="task.products" row-key="id" :expand-row-keys="expanded">
    <ElTableColumn type="expand" width="36">
      <template #default="{ row }">
        <div class="flex gap-24px py-10px pl-52px pr-16px">
          <FactList
            class="min-w-0 flex-1"
            :facts="[
              { label: '包装要求', value: row.packaging_method },
              { label: '备注', value: row.special_requirements }
            ]"
          />
          <div v-if="row.images?.length > 1" class="flex flex-wrap gap-8px" aria-label="产品附图">
            <ProductImage
              v-for="image in asProduct(row).images.slice(1)"
              :key="image.id"
              :src="imageUrl(image.id)"
              :name="image.name"
            />
          </div>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="图片" width="68">
      <template #default="{ row }">
        <ProductImage
          :src="row.images?.[0] ? imageUrl(row.images[0].id) : ''"
          :name="row.images?.[0]?.name || productTitle(asProduct(row))"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="产品" min-width="150">
      <template #default="{ row }">
        <strong class="font-500">{{ productTitle(asProduct(row)) }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn label="货号" min-width="96">
      <template #default="{ row }">{{ row.item_number || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="84">
      <template #default="{ row }">{{ productColor(asProduct(row)) || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="规格" min-width="130">
      <template #default="{ row }">{{ productSpecification(asProduct(row)) || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="材质" min-width="130">
      <template #default="{ row }">{{ row.material || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="数量" width="104" align="right">
      <template #default="{ row }">{{ formatQuantity(row.quantity, productUnit(asProduct(row))) }}</template>
    </ElTableColumn>
    <ElTableColumn label="人民币单价" width="104" align="right">
      <template #default="{ row }">{{ formatAmount(String(row.local_unit_price ?? ''), '¥') }}</template>
    </ElTableColumn>
    <ElTableColumn label="人民币金额" width="124" align="right">
      <template #default="{ row }">{{ formatAmount(String(row.local_total_amount ?? ''), '¥') }}</template>
    </ElTableColumn>
    <template #empty>{{ emptyText }}</template>
  </ElTable>
</template>
