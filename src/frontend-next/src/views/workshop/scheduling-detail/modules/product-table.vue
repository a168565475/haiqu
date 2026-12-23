<script setup lang="ts">
import { scheduleProductImageUrl } from '@/api/productionScheduling';
import { formatDate, formatQuantity } from '@/utils/format';
import { milestoneFields } from '@/components/productionScheduling/productPlan';
import ProductImage from '@/components/products/ProductImage.vue';
import type { ScheduleProduct } from '@/types/productionScheduling';

/** 每个产品一行；多个产品时点行切换下方的作业、外发和领料 */
const props = defineProps<{ products: ScheduleProduct[]; productionTaskId: string }>();
const activeId = defineModel<string>('activeId', { required: true });

const imageUrl = (row: ScheduleProduct) =>
  row.image_file_id ? scheduleProductImageUrl(props.productionTaskId, row.image_file_id) : '';

const craftText = (row: ScheduleProduct, type: string) =>
  row.crafts
    .filter(craft => craft.craft_type === type)
    .map(craft => craft.name)
    .join('、') || '—';

const rowClass = ({ row }: { row: ScheduleProduct }) => {
  if (props.products.length < 2) return '';
  return row.id === activeId.value ? 'is-switchable is-active-product' : 'is-switchable';
};
</script>

<template>
  <ElTable
    :data="products"
    row-key="id"
    class="detail-products"
    :row-class-name="rowClass"
    @row-click="activeId = $event.id"
  >
    <ElTableColumn v-if="products.length > 1" width="40" align="center" fixed="left">
      <template #default="{ row }">
        <ElRadio
          v-model="activeId"
          :value="row.id"
          :aria-label="`查看${row.product.product_name || '未命名产品'} ${row.product.color_name || ''}的执行情况`"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="图片" width="60">
      <template #default="{ row }">
        <ProductImage :src="imageUrl(row)" :name="`${row.product.product_name || '产品'}图片`" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="产品名称" min-width="160">
      <template #default="{ row }">
        <strong class="block font-500">{{ row.product.product_name || '未命名产品' }}</strong>
        <span class="block text-12px text-secondary">
          编号 {{ row.product.item_number || row.product.product_number || '—' }}
        </span>
        <span class="block text-12px text-secondary">
          规格
          <span data-field="specification">
            {{ (row.product.specification_display ?? row.product.specification) || '—' }}
          </span>
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="72">
      <template #default="{ row }">
        <span data-field="color">{{ row.product.color_name || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="材质" min-width="72">
      <template #default="{ row }">
        <span data-field="material">{{ row.product.material || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="订单数量" min-width="84" align="right">
      <template #default="{ row }">{{ formatQuantity(row.source_quantity, row.unit_name) }}</template>
    </ElTableColumn>
    <ElTableColumn label="排产数量" min-width="84" align="right">
      <template #default="{ row }">{{ formatQuantity(row.planned_quantity, row.unit_name) }}</template>
    </ElTableColumn>
    <ElTableColumn
      v-for="field in milestoneFields"
      :key="field.key"
      :label="field.label.replace('时间', '')"
      min-width="92"
    >
      <template #default="{ row }">{{ formatDate(row[field.key]) }}</template>
    </ElTableColumn>
    <ElTableColumn label="厂内工艺" min-width="96">
      <template #default="{ row }">{{ craftText(row, 'INTERNAL') }}</template>
    </ElTableColumn>
    <ElTableColumn label="厂外工艺" min-width="96">
      <template #default="{ row }">{{ craftText(row, 'EXTERNAL') }}</template>
    </ElTableColumn>
    <template #empty>暂无产品</template>
  </ElTable>
</template>

<style scoped lang="scss">
@use './table';

.detail-products {
  @include table.compact;

  :deep(.is-switchable) {
    cursor: pointer;
  }

  :deep(.is-active-product > td.el-table__cell) {
    background: var(--erp-color-selected);
  }

  :deep(.el-radio) {
    height: 20px;
    margin: 0;
  }

  :deep(.el-radio__label) {
    display: none;
  }
}
</style>
