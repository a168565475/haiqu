<script setup lang="ts">
import TitleCell from '@/components/list/title-cell.vue';
import ProductImage from '@/components/products/ProductImage.vue';
import type { InquiryItem } from '@/types/inquiry';
import { money } from '../create-model';
import type { ManualProduct } from '../create-model';

defineProps<{
  products: ManualProduct[];
  editingKey: string;
  /** 导入的产品行由文件决定，不能移除 */
  removable: boolean;
  unitName: (item: InquiryItem) => string;
  description: (row: ManualProduct) => string;
  amount: (row: ManualProduct) => string | null;
}>();
const emit = defineEmits<{ edit: [row: ManualProduct]; remove: [index: number] }>();
const asProduct = (row: unknown) => row as ManualProduct;
</script>

<template>
  <ElTable :data="products" row-key="key" empty-text="尚未录入产品">
    <ElTableColumn label="图片" width="68">
      <template #default="{ row }">
        <ProductImage :src="row.preview" :name="row.item.product_description" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="产品" min-width="200">
      <template #default="{ row }">
        <TitleCell :title="row.item.product_description" :note="description(asProduct(row))" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="本次生产量" width="130" align="right">
      <template #default="{ row }">{{ row.item.quantity }} {{ unitName(row.item) }}</template>
    </ElTableColumn>
    <ElTableColumn label="人民币单价" width="120" align="right">
      <template #default="{ row }">{{ money(row.item.target_unit_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="本次金额" width="130" align="right">
      <template #default="{ row }">
        {{ money(amount(asProduct(row))) }}
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="120">
      <template #default="{ row, $index }">
        <ElButton link type="primary" :disabled="row.key === editingKey" @click="emit('edit', asProduct(row))">
          {{ row.key === editingKey ? '编辑中' : '编辑' }}
        </ElButton>
        <ElButton v-if="removable" link type="danger" @click="emit('remove', $index)">移除</ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
