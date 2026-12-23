<script setup lang="ts">
import { computed } from 'vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { detailQuantity, specification } from '@/views/workshop/semi-receipts/receipt-display';
import OutboundSummary from '../../OutboundSummary.vue';
import ReceiptBatchColors from '../../ReceiptBatchColors.vue';
import { outboundDestination, outboundProducts } from '../record-display';

/** 整单出库按领料单一行展示；没有整单资料的旧流水逐条列出实物属性 */
const props = defineProps<{ rows: SemiReceiptRecord[] }>();
const hasDocuments = computed(() => !props.rows.length || props.rows.some(row => row.outbound));
</script>

<template>
  <template v-if="hasDocuments">
    <ElTableColumn label="领料车间 / 加工厂" min-width="150" show-overflow-tooltip>
      <template #default="{ row }">{{ outboundDestination(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="product" label="产品" min-width="126" show-overflow-tooltip />
    <ElTableColumn label="产品颜色" min-width="120">
      <template #default="{ row }">
        <ReceiptBatchColors
          v-if="row.outbound?.products?.length"
          :products="outboundProducts(row)"
          quantity-label="本次出库"
        />
        <template v-else>{{ row.product_color || '—' }}</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="部位 / 裁片" min-width="150">
      <template #default="{ row }">
        <OutboundSummary v-if="row.outbound" :lines="row.outbound.lines" />
        <ProcessingMaterialDetails v-else :materials="row">{{ row.attributes.part_name }}</ProcessingMaterialDetails>
      </template>
    </ElTableColumn>
  </template>
  <template v-else>
    <ElTableColumn prop="product" label="产品" min-width="126" show-overflow-tooltip />
    <ElTableColumn label="部位" min-width="110">
      <template #default="{ row }">
        <ProcessingMaterialDetails :materials="row">{{ row.attributes.part_name }}</ProcessingMaterialDetails>
        <div class="ellipsis-text text-12px text-secondary">{{ row.attributes.category || '—' }}</div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="材质 / 规格" min-width="140">
      <template #default="{ row }">
        <div class="ellipsis-text">{{ row.attributes.material || '—' }}</div>
        <div class="ellipsis-text text-12px text-secondary" :title="specification(row.attributes)">
          {{ specification(row.attributes) }}
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="86" show-overflow-tooltip>
      <template #default="{ row }">{{ row.attributes.color || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="厚度" min-width="72">
      <template #default="{ row }">{{ row.attributes.tube_thickness || row.attributes.thickness || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="加工阶段" min-width="96" show-overflow-tooltip>
      <template #default="{ row }">{{ row.stage || '—' }}</template>
    </ElTableColumn>
  </template>
  <ElTableColumn label="本次出库" min-width="130" align="right" show-overflow-tooltip>
    <template #default="{ row }">{{ detailQuantity(row) }}</template>
  </ElTableColumn>
</template>
