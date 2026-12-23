<script setup lang="ts">
import { computed } from 'vue';
import { scheduleProductImageUrl } from '@/api/productionScheduling';
import { craftFields, milestoneFields } from '@/components/productionScheduling/productPlan';
import type { PlanCraftOption, ProductPlan } from '@/components/productionScheduling/productPlan';
import ProductImage from '@/components/products/ProductImage.vue';
import type { Draft, ProductRow } from '../draft';
import { productBlocker } from '../draft';

/** 勾选要排的产品、填排产数量；日期和工艺在上方统一填写，这里只显示结果 */
const props = defineProps<{ rows: ProductRow[]; crafts: PlanCraftOption[]; showTask: boolean }>();
const emit = defineEmits<{ select: [item: Draft, selected: boolean]; quantity: [item: Draft, value: number] }>();

const craftNames = computed(() => new Map(props.crafts.map(craft => [craft.id, craft.name])));
const blocked = (item: Draft) => item.product.bom_status !== 'VERIFIED';
const rowKey = (row: ProductRow) => row.item.product_line_id;

const imageUrl = ({ task, product }: Draft) =>
  product.image_file_id ? scheduleProductImageUrl(task.id, product.image_file_id) : '';

const specification = ({ product }: Draft) => product.specification_display ?? product.specification;

const productNote = (item: Draft) => [item.product.item_number, specification(item)].filter(Boolean).join(' · ') || '—';

function craftText({ item, plan }: ProductRow, key: (typeof craftFields)[number]['key']) {
  if (!item.selected) return '—';
  return (
    plan[key]
      .map(id => craftNames.value.get(id))
      .filter(Boolean)
      .join('、') || '—'
  );
}

const dateText = ({ item, plan }: ProductRow, key: keyof ProductPlan) => (item.selected && plan[key]) || '—';
</script>

<template>
  <ElTable :data="rows" :row-key="rowKey" class="schedule-products">
    <ElTableColumn label="序号" width="60" fixed="left">
      <template #default="{ row, $index }">
        <ElCheckbox
          :model-value="row.item.selected"
          :disabled="blocked(row.item)"
          :aria-label="`选择${row.item.product.product_name}`"
          @update:model-value="emit('select', row.item, Boolean($event))"
        >
          {{ $index + 1 }}
        </ElCheckbox>
      </template>
    </ElTableColumn>
    <ElTableColumn label="图片" width="48" fixed="left">
      <template #default="{ row }">
        <ProductImage :src="imageUrl(row.item)" :name="`${row.item.product.product_name || '产品'}图片`" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="产品名称" min-width="148" fixed="left">
      <template #default="{ row }">
        <strong class="block font-500">{{ row.item.product.product_name || '—' }}</strong>
        <span class="block text-12px text-secondary">{{ productNote(row.item) }}</span>
        <span v-if="productBlocker(row.item)" class="block text-12px text-warning">
          {{ productBlocker(row.item) }}
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="68">
      <template #default="{ row }">{{ row.item.product.color_name || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="材质" min-width="68">
      <template #default="{ row }">{{ row.item.product.material || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="showTask" label="生产任务单" min-width="112">
      <template #default="{ row }">{{ row.item.task.task_number }}</template>
    </ElTableColumn>
    <ElTableColumn label="订单数量" min-width="80" align="right">
      <template #default="{ row }">
        {{ row.item.source_quantity.toLocaleString('zh-CN') }} {{ row.item.product.unit_name }}
      </template>
    </ElTableColumn>
    <ElTableColumn label="排产数量" width="104">
      <template #default="{ row }">
        <ElInputNumber
          class="w-88px!"
          :model-value="row.item.planned_quantity"
          :disabled="!row.item.selected || blocked(row.item)"
          :min="1"
          :max="row.item.source_quantity"
          :step="1"
          :precision="0"
          :controls="false"
          :aria-label="`${row.item.product.product_name}排产数量`"
          :title="`最多 ${row.item.source_quantity} ${row.item.product.unit_name}`"
          @update:model-value="emit('quantity', row.item, $event as number)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn
      v-for="field in milestoneFields"
      :key="field.key"
      :label="field.label.replace('时间', '')"
      min-width="92"
    >
      <template #default="{ row }">{{ dateText(row, field.key) }}</template>
    </ElTableColumn>
    <ElTableColumn v-for="field in craftFields" :key="field.key" :label="field.label" min-width="90">
      <template #default="{ row }">{{ craftText(row, field.key) }}</template>
    </ElTableColumn>
    <template #empty>
      <div class="flex-col-center gap-12px py-32px"><slot name="empty" /></div>
    </template>
  </ElTable>
</template>

<style scoped lang="scss">
.schedule-products {
  :deep(.cell) {
    padding: 0 8px;
    line-height: 18px;
  }

  :deep(.el-table__body .cell) {
    padding-block: 6px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 16px;
  }

  :deep(.el-checkbox__label) {
    padding-left: 6px;
  }
}
</style>
