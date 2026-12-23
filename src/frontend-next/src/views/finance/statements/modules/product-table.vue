<script setup lang="ts">
import { computed } from 'vue';
import type { StatementEditor } from '../use-statement-editor';
import { PRODUCT_PAGE_SIZE } from '../use-statement-products';

/** 填写时勾选任务产品并核对单价；查看时显示已保存的产品行 */
const props = defineProps<{ editor: StatementEditor }>();
const {
  mode,
  record,
  task,
  products,
  prices,
  customPriceIds,
  selected,
  selectedIds,
  productPage,
  productTotal,
  productLoading,
  productError,
  sourceChanged,
  productSelectionBlocked,
  formLocked,
  linePreview,
  priceError,
  toggleProduct,
  loadProducts
} = props.editor;

const viewing = computed(() => mode.value === 'detail');
const emptyText = computed(() => {
  if (viewing.value) return '没有已保存产品行';
  if (productLoading.value) return '正在加载任务产品…';
  if (productError.value) return '产品尚未成功加载';
  return task.value ? '该任务没有产品明细' : '请先选择生产任务单';
});
const pagingLocked = computed(() => formLocked.value || productLoading.value || sourceChanged.value);
</script>

<template>
  <section class="statement-products flex-col gap-8px">
    <header class="flex-y-center gap-12px">
      <h3 class="text-14px font-600">对账产品</h3>
      <template v-if="!viewing && task">
        <span class="text-secondary">已选 {{ selected.length }} 行</span>
        <ElButton link type="primary" :disabled="pagingLocked" @click="loadProducts()">刷新产品</ElButton>
      </template>
    </header>
    <ElTable v-loading="productLoading" :data="viewing ? selected : products" row-key="id">
      <ElTableColumn v-if="!viewing" label="选择" width="54" align="center">
        <template #default="{ row }">
          <ElCheckbox
            :model-value="selectedIds.has(row.id)"
            :disabled="
              formLocked || productLoading || (!selectedIds.has(row.id) && (!row.selectable || productSelectionBlocked))
            "
            :aria-label="`选择产品${row.product_name_snapshot}`"
            @change="toggleProduct(row, Boolean($event))"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="item_number_snapshot" label="货号" min-width="100" show-overflow-tooltip />
      <ElTableColumn label="品名" min-width="180">
        <template #default="{ row }">
          <span>{{ row.product_name_snapshot }}</span>
          <small v-if="!viewing && !row.selectable" class="block text-12px text-danger">
            {{ row.reason || '当前不可选' }}
          </small>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="specification_snapshot" label="规格" min-width="150" show-overflow-tooltip />
      <ElTableColumn prop="unit_name" label="单位" width="60" />
      <ElTableColumn prop="quantity" label="完整数量" width="96" align="right" />
      <ElTableColumn prop="reference_unit_price_cny" label="参考单价" width="100" align="right" />
      <ElTableColumn label="对账单价" width="136" align="right">
        <template #default="{ row, $index }">
          <span v-if="viewing">{{ prices[row.id] }}</span>
          <template v-else>
            <ElInput
              v-model="prices[row.id]"
              class="max-w-112px"
              :disabled="formLocked || productLoading || !selectedIds.has(row.id)"
              :aria-label="`第${$index + 1}行对账单价`"
              inputmode="decimal"
              @update:model-value="customPriceIds.add(row.id)"
            />
            <small v-if="priceError(row)" class="block text-left text-12px text-danger">{{ priceError(row) }}</small>
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="金额（元）" min-width="128" align="right">
        <template #default="{ row, $index }">
          {{ viewing ? record?.lines[$index]?.amount : linePreview(row) }}
        </template>
      </ElTableColumn>
      <template #empty>{{ emptyText }}</template>
    </ElTable>
    <ElPagination
      v-if="!viewing && productTotal > PRODUCT_PAGE_SIZE"
      class="self-end"
      :current-page="productPage"
      :total="productTotal"
      :page-size="PRODUCT_PAGE_SIZE"
      :disabled="pagingLocked"
      layout="prev, pager, next"
      @current-change="loadProducts($event)"
    />
  </section>
</template>
