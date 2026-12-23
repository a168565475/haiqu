<script setup lang="ts">
import { computed } from 'vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { batchProduct } from '@/views/workshop/semi-receipts/receipt-display';
import type { Placement } from '../use-placement';

/** 一次提交的几款色：每款保留自己的入库单号，待入库时可以逐色改库区或单独删除 */
const props = defineProps<{ detail: SemiReceiptRecord; placement: Placement; confirming: boolean; busy: boolean }>();
const emit = defineEmits<{ remove: [row: SemiReceiptRecord] }>();

const items = computed(() => props.detail.batch_items || []);
const editable = computed(
  () => props.placement.warehousePlacement.value && !props.placement.sharedSewingPlacement.value
);
const canDeleteMember = computed(() => items.value.some(item => item.can_delete));
const place = (row: SemiReceiptRecord) => props.placement.placements.value[row.id]!;

function changeWarehouse(row: SemiReceiptRecord, warehouse: string) {
  Object.assign(place(row), { warehouse, zone: '' });
}
</script>

<template>
  <section :aria-label="placement.warehousePlacement.value ? '分款入库' : '分款明细'">
    <h3 class="mb-8px font-600">{{ placement.warehousePlacement.value ? '分款入库' : '分款明细' }}</h3>
    <ElTable :data="items" row-key="id" data-testid="receipt-batches">
      <ElTableColumn prop="receipt_number" label="入库单号" min-width="150" show-overflow-tooltip />
      <ElTableColumn prop="product" label="产品" min-width="140" show-overflow-tooltip />
      <ElTableColumn label="产品颜色" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.product_color || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="本次入库" min-width="110" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ batchProduct(row).quantity }}</template>
      </ElTableColumn>
      <template v-if="editable">
        <ElTableColumn label="半成品仓" width="176">
          <template #default="{ row }">
            <ElSelect
              :model-value="place(row).warehouse"
              :aria-label="`${row.product_color}半成品仓`"
              :disabled="confirming || !placement.warehouseOptions.value.length"
              placeholder="选择半成品仓"
              @update:model-value="changeWarehouse(row, $event)"
            >
              <ElOption v-for="[id, name] in placement.warehouseOptions.value" :key="id" :label="name" :value="id" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn label="库区" width="148">
          <template #default="{ row }">
            <ElSelect
              v-model="place(row).zone"
              :aria-label="`${row.product_color}库区`"
              :disabled="confirming || !place(row).warehouse"
              placeholder="选择库区"
            >
              <ElOption
                v-for="zone in placement.zonesFor(place(row).warehouse)"
                :key="zone.id"
                :value="zone.id"
                :label="zone.name"
              />
            </ElSelect>
          </template>
        </ElTableColumn>
      </template>
      <template v-else-if="detail.status !== 'PENDING'">
        <ElTableColumn label="半成品仓" min-width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.warehouse || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="库区" min-width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ row.zone || '—' }}</template>
        </ElTableColumn>
      </template>
      <ElTableColumn label="备注" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ row.remark || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="canDeleteMember" label="操作" width="72" fixed="right">
        <template #default="{ row }">
          <ElButton
            v-if="row.can_delete"
            link
            type="danger"
            data-testid="delete-batch-item"
            :disabled="busy"
            @click="emit('remove', row)"
          >
            删除
          </ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
  </section>
</template>
