<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue';
import FactList from '@/components/page/fact-list.vue';
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue';
import type { ReceiptRecordDetail } from '@/types/inventory';
import type { MaterialStockRecord } from '@/types/materialStockRecords';
import OutboundDocumentLines from '../../OutboundDocumentLines.vue';

const props = defineProps<{
  detail?: MaterialStockRecord;
  purchaseDocument?: ReceiptRecordDetail;
  loading: boolean;
  error: string;
}>();
const emit = defineEmits<{ closed: [] }>();
const visible = defineModel<boolean>({ required: true });

/** 只列有内容的项 */
const facts = computed(() => {
  const record = props.detail;
  if (!record) return [];
  const items: Array<[string, string | undefined]> = record.outbound
    ? [
        ['生产任务单号', record.task_number],
        ['出库单号', record.outbound.number],
        ['外发总单', record.outbound.order_number],
        ['领料车间', record.outbound.workshop],
        ['出库日期', record.business_date],
        ['类型', record.movement_label],
        ['领用人', record.recipient_name],
        ['发料／经手人', record.actor_name]
      ]
    : [
        ['原单号', record.voucher_number],
        ['原分区', record.origin_section_display],
        ['类型', record.movement_label],
        ['业务日期', record.business_date],
        ['生产任务单号', record.task_number],
        ['品名', record.item_name],
        ['规格／箱规', record.specification],
        ['颜色', record.color],
        ['本次数量', formatQuantity(record.actual_quantity, record.stock_unit)],
        ['仓库／库区', `${record.warehouse_name} / ${record.zone_name}`],
        ['经手人', record.actor_name],
        ['领用人', record.recipient_name],
        ['供应商／加工点', record.counterparty],
        ['备注', record.note]
      ];
  return items.filter(([, value]) => value).map(([label, value]) => ({ label, value }));
});
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="detail?.outbound ? '材料出库详情' : '原单明细'"
    width="80vw"
    :height="600"
    @closed="emit('closed')"
  >
    <div v-if="detail" v-loading="loading" class="flex-col gap-16px">
      <FactList class="grid-cols-3 grid! gap-x-24px!" :facts="facts" :label-width="96" />
      <OutboundDocumentLines v-if="detail.outbound" :document="detail.outbound" />
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <PurchaseInboundHistory
        v-if="purchaseDocument?.source === 'PURCHASE'"
        :purchase-order-id="purchaseDocument.data.purchase_order_id"
        :inbounds="[purchaseDocument.data]"
        embedded
        expand-single
      >
        <template #material-details="{ quantity }">
          <ReceiptRecordMaterialTables
            :receipt="{ ...purchaseDocument, productionTaskNumber: detail.task_number, formatQuantity: quantity }"
          />
        </template>
      </PurchaseInboundHistory>
    </div>
    <template #footer><ElButton @click="visible = false">关闭</ElButton></template>
  </AppWindowDialog>
</template>
