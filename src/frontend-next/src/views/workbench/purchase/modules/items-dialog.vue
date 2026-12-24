<script setup lang="ts">
import { computed, ref } from 'vue';
import { getPurchaseWorkbenchItems } from '@/api/purchaseWorkbench';
import { arrivalQuantity, coverageQuantity } from '@/utils/purchaseTrackingQuantities';
import type { PurchaseWorkbenchCategory, PurchaseWorkbenchRow } from '@/types/purchaseWorkbench';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import ActionLink from '../../components/action-link.vue';
import DialogShell from '../../components/items-dialog.vue';
import { useRequest } from '../../components/use-request';
import { itemDestination } from '../item-destination';
import { orderPage } from '../purchase-flow';

/** 待办清单：未下单按任务列，缺料和变更按需求列，其余按到货列 */
const props = defineProps<{ category: PurchaseWorkbenchCategory; title: string; supplier?: string }>();
const emit = defineEmits<{ close: [] }>();
const page = ref(1);
const { data, error, retry } = useRequest(
  [() => props.category, page],
  signal => getPurchaseWorkbenchItems(props.category, page.value, signal, props.supplier),
  '加载采购明细'
);

const auth = useAuthStore();
const canOrder = computed(() => props.category === 'unstarted' && canOpenPage('purchase-order-create', auth));
const rows = computed(() => data.value?.data ?? []);
const coverage = computed(() => props.category === 'shortage' || props.category === 'bom_changed');

function coverageNote(row: PurchaseWorkbenchRow) {
  if (props.category === 'bom_changed') return row.verification_notes.join('、') || '需求变化待核对';
  return ('latest_purchase_date' in row && row.latest_purchase_date) || '待核对';
}
</script>

<template>
  <DialogShell
    v-model:page="page"
    :title="title"
    :width="category === 'unstarted' ? 560 : 1120"
    :loading="!data"
    :error="error"
    :empty-text="rows.length ? '' : '当前没有这类待办。'"
    :total="data?.meta.total ?? 0"
    :unit="category === 'unstarted' ? '张任务' : '项'"
    :page-size="20"
    @retry="retry"
    @close="emit('close')"
  >
    <ElTable :data="rows" row-key="row_key" max-height="520">
      <ElTableColumn label="生产任务单号" min-width="136" fixed="left">
        <template #default="{ row }">
          <RouterLink class="item-link" :to="itemDestination(category, row)">{{ row.task_number }}</RouterLink>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="category === 'unstarted'" label="待买物料" min-width="120">
        <template #default="{ row }">{{ row.material_count ?? '—' }} 项</template>
      </ElTableColumn>
      <template v-else>
        <ElTableColumn label="产品" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.product_name || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn label="物料" min-width="170">
          <template #default="{ row }">
            {{ row.material_name || '—' }}
            <small v-if="row.specification" class="block text-12px text-secondary">{{ row.specification }}</small>
          </template>
        </ElTableColumn>
        <template v-if="coverage">
          <ElTableColumn label="需求量" width="110" align="right">
            <template #default="{ row }">{{ coverageQuantity(row, 'required') }}</template>
          </ElTableColumn>
          <ElTableColumn label="已采购" width="110" align="right">
            <template #default="{ row }">{{ coverageQuantity(row, 'purchased') }}</template>
          </ElTableColumn>
          <ElTableColumn label="还需采购" width="110" align="right">
            <template #default="{ row }">{{ coverageQuantity(row, 'remaining') }}</template>
          </ElTableColumn>
          <ElTableColumn :label="category === 'bom_changed' ? '变更提示' : '最晚采购日'" min-width="130">
            <template #default="{ row }">{{ coverageNote(row) }}</template>
          </ElTableColumn>
        </template>
        <template v-else>
          <ElTableColumn label="供应商 / 采购单" min-width="150">
            <template #default="{ row }">
              {{ row.supplier_name || '待核对' }}
              <small class="block text-12px text-secondary">{{ row.purchase_order_no }}</small>
            </template>
          </ElTableColumn>
          <ElTableColumn label="采购量" width="104" align="right">
            <template #default="{ row }">{{ arrivalQuantity(row, 'ordered') }}</template>
          </ElTableColumn>
          <ElTableColumn label="已收 / 尚欠" width="116" align="right">
            <template #default="{ row }">
              {{ arrivalQuantity(row, 'received') }}
              <small class="block text-12px text-secondary">尚欠 {{ arrivalQuantity(row, 'unreceived') }}</small>
            </template>
          </ElTableColumn>
          <ElTableColumn label="供应商交期" width="104">
            <template #default="{ row }">{{ row.delivery_date || '待补' }}</template>
          </ElTableColumn>
          <ElTableColumn label="材料入库日" width="104">
            <template #default="{ row }">{{ row.material_inbound_date || '待核对' }}</template>
          </ElTableColumn>
        </template>
      </template>
      <ElTableColumn v-if="canOrder" label="操作" width="112" align="center">
        <template #default="{ row }">
          <ActionLink :to="orderPage(row)" label="去下单" :subject="row.task_number" />
        </template>
      </ElTableColumn>
    </ElTable>
  </DialogShell>
</template>

<style scoped>
.item-link {
  color: var(--erp-color-selected-text);
  font-weight: 500;
}

.item-link:hover {
  text-decoration: underline;
}
</style>
