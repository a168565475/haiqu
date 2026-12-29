<script setup lang="ts">
import { provide, ref } from 'vue';
import { activeReceiptTip } from '@/composables/useReceiptSets';
import { formatQuantity } from '@/utils/format';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue';
import { boxWarning, quantityWarning } from '../use-outbound-form';
import type { OutboundRow } from '../use-outbound-form';

/** 可出库的入库批次，只有填了数量的行会出库 */
defineProps<{ rows: OutboundRow[]; loading: boolean; locked: boolean }>();

const table = ref<HTMLElement>();
provide(activeReceiptTip, ref(''));

const inputName = (row: OutboundRow) => `${row.actual_color || row.product_name_snapshot} ${row.location_number}`;

function focusFirst() {
  table.value?.querySelector<HTMLInputElement>('.outbound-quantity input')?.focus({ preventScroll: true });
}
defineExpose({ focusFirst });
</script>

<template>
  <div ref="table" class="outbound-table" @keydown.down.enter="focusTableInputBelow">
    <ElTable :data="rows" row-key="id" :empty-text="loading ? '加载中' : '暂无可出库批次'">
      <ElTableColumn label="任务单号 / 原单号" min-width="150" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">{{ row.task_number_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="品名 / 规格" min-width="116">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_name_snapshot">{{ row.product_name_snapshot }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.specification_snapshot">
            {{ row.specification_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="76" show-overflow-tooltip>
        <template #default="{ row }">{{ row.actual_color || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="仓库 / 库区" min-width="136" show-overflow-tooltip>
        <template #default="{ row }">
          {{ [row.warehouse_name, row.zone_name].filter(Boolean).join(' / ') || '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="库位" min-width="76" show-overflow-tooltip>
        <template #default="{ row }">{{ row.location_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源入库批次" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ row.receipt_number || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="产品编码 / 货号" min-width="124">
        <template #default="{ row }">
          <div class="ellipsis-text" :title="row.product_code_snapshot">{{ row.product_code_snapshot || '—' }}</div>
          <div class="ellipsis-text text-12px text-secondary" :title="row.item_number_snapshot">
            {{ row.item_number_snapshot || '—' }}
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="类别" min-width="80" show-overflow-tooltip>
        <template #default="{ row }">{{ row.category_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="88" show-overflow-tooltip>
        <template #default="{ row }">{{ row.material_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="可出库" width="84" align="right" fixed="right" show-overflow-tooltip>
        <template #default="{ row }">{{ formatQuantity(row.remaining_quantity, row.unit_name) }}</template>
      </ElTableColumn>
      <ElTableColumn label="出库数量" width="144" fixed="right">
        <template #default="{ row }">
          <ReceiptQuantityInput
            v-model="row.outbound_quantity"
            class="outbound-quantity w-full!"
            :error="quantityWarning(row)"
            :disabled="locked"
            inputmode="numeric"
            placeholder="填写数量"
            :aria-label="`${inputName(row)} 出库数量`"
          >
            <template #suffix>{{ row.unit_name }}</template>
          </ReceiptQuantityInput>
        </template>
      </ElTableColumn>
      <ElTableColumn label="每箱数量" width="144" fixed="right">
        <template #default="{ row }">
          <ReceiptQuantityInput
            v-model="row.outbound_quantity_per_box"
            class="w-full!"
            :error="boxWarning(row)"
            :disabled="locked"
            inputmode="numeric"
            :aria-label="`${inputName(row)} 每箱数量`"
          >
            <template #suffix>{{ row.unit_name }}/箱</template>
          </ReceiptQuantityInput>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="64" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" :disabled="locked" @click="row.outbound_quantity = ''">清零</ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
  </div>
</template>

<style scoped lang="scss">
.outbound-table {
  :deep(input) {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  :deep(.el-input__wrapper:has(input[aria-invalid='true'])) {
    outline: 1px solid var(--erp-color-danger);
    outline-offset: -1px;
  }
}
</style>
