<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchReceipts } from '@/api/inventory';
import { apiErrorMessage } from '@/utils/api-error';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { FinishedGoodsReceipt } from '@/types/inventory';
import { notCalculated, remainingTotal, stockScope } from '../stock-display';
import type { StockRow, StockScope } from '../stock-display';

/** 这一行库存分别放在哪些库位 */
const visible = ref(false);
const loading = ref(false);
const error = ref('');
const target = ref<StockRow>();
const locations = ref<FinishedGoodsReceipt[]>([]);
const total = computed(() => remainingTotal(locations.value));
let latest = 0;

async function open(row: StockRow, applied: StockScope) {
  latest += 1;
  const current = latest;
  visible.value = true;
  loading.value = true;
  error.value = '';
  target.value = row;
  locations.value = [];
  try {
    const result = await fetchReceipts(stockScope(row, applied));
    if (current === latest) locations.value = result.filter(item => item.remaining_quantity > 0);
  } catch (cause) {
    if (current === latest) error.value = apiErrorMessage(cause, { fallback: '库位详情读取失败。' });
  } finally {
    if (current === latest) loading.value = false;
  }
}

onBeforeUnmount(() => {
  latest += 1;
});
defineExpose({ open });
</script>

<template>
  <AppWindowDialog v-model="visible" title="成品汇总 · 库位详情" :width="1180" :height="560" destroy-on-close>
    <div v-loading="loading" class="min-h-200px flex-col gap-16px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <template v-else-if="target">
        <div class="flex-y-center gap-12px" data-testid="stock-summary">
          <h2 class="text-16px font-600">{{ target.task_number || '—' }}</h2>
          <span>{{ target.product_name }}</span>
          <span class="text-secondary">当前库存 {{ total }}</span>
        </div>
        <ElTable
          :data="locations"
          row-key="id"
          :empty-text="loading ? '加载中' : '当前范围已无可用库存'"
          data-testid="stock-locations"
        >
          <ElTableColumn prop="receipt_number" label="入库单号" min-width="150" fixed="left" show-overflow-tooltip />
          <ElTableColumn prop="product_name_snapshot" label="品名" min-width="120" show-overflow-tooltip />
          <ElTableColumn label="颜色" min-width="90" show-overflow-tooltip>
            <template #default="{ row }">{{ row.actual_color || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="规格" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.specification_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="材质" min-width="100" show-overflow-tooltip>
            <template #default="{ row }">{{ row.material_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="产品编码" min-width="110" show-overflow-tooltip>
            <template #default="{ row }">{{ row.product_code_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="货号" min-width="96" show-overflow-tooltip>
            <template #default="{ row }">{{ row.item_number_snapshot || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="仓库 / 库区" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">
              {{ [row.warehouse_name, row.zone_name].filter(Boolean).join(' / ') || '—' }}
            </template>
          </ElTableColumn>
          <ElTableColumn label="库位" min-width="90" show-overflow-tooltip>
            <template #default="{ row }">{{ row.location_number || '—' }}</template>
          </ElTableColumn>
          <ElTableColumn label="当前数量" min-width="100" align="right" fixed="right">
            <template #default="{ row }">{{ formatQuantity(row.remaining_quantity, row.unit_name) }}</template>
          </ElTableColumn>
          <ElTableColumn label="占用箱位" min-width="84" align="right" fixed="right">
            <template #default="{ row }">{{ notCalculated(row.remaining_box_slots) }}</template>
          </ElTableColumn>
        </ElTable>
      </template>
    </div>
    <template #footer><ElButton @click="visible = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>
