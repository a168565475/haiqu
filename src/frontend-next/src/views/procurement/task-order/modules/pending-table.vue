<script setup lang="ts">
import { computed, markRaw } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import PurchaseQuantitySources from '../../PurchaseQuantitySources.vue';
import { purchaseMaterialName } from '../../purchaseMaterialDisplay';
import { formatScaled } from '../../purchaseAmounts';
import DeliveryCell from '../../order-form/modules/cells/delivery-cell.vue';
import PriceCell from '../../order-form/modules/cells/price-cell.vue';
import QuantityCell from '../../order-form/modules/cells/quantity-cell.vue';
import SpecificationCell from '../../order-form/modules/cells/specification-cell.vue';
import SupplierCell from '../../order-form/modules/cells/supplier-cell.vue';
import { demandText, orderedText, supplierHint } from '../task-lines';
import type { TaskLineDraft } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';

/** 待下单的行。每个可编辑格是独立组件，输入时只更新自己这一格 */
const emit = defineEmits<{ skip: [line: TaskLineDraft] }>();
const { taskLines, canEdit, busy, loading, missingOf, amountOf, removeExtra } = useTaskOrderContext();

// 表格只需观察行的增减和顺序，格内仍绑定原来的响应式明细。
const rows = computed(() => markRaw(taskLines.value.slice()));
const asLine = (row: unknown) => row as TaskLineDraft;

function subtotal(line: TaskLineDraft) {
  const amount = amountOf(line);
  return amount > 0n ? `¥${formatScaled(amount)}` : '';
}
/** 同一种布不同颜色是几行，颜色必须看得见 */
const colorText = (line: TaskLineDraft) => (line.material_color === '—' ? '' : (line.material_color ?? ''));
const status = (line: TaskLineDraft) => {
  const missing = missingOf(line);
  return missing.length
    ? ({ tone: 'waiting', label: `还差 ${missing.join('、')}` } as const)
    : ({ tone: 'done', label: '可以下单' } as const);
};
</script>

<template>
  <ElTable
    v-loading="loading"
    :data="rows"
    row-key="purchase_group_line_id"
    class="pending-table"
    data-testid="pending-lines"
  >
    <ElTableColumn label="物料" min-width="176" fixed>
      <template #default="{ row }">
        <strong class="block truncate font-600" :title="purchaseMaterialName(row)">
          {{ purchaseMaterialName(row) }}
        </strong>
        <div class="flex gap-4px text-12px text-secondary leading-18px">
          <SpecificationCell class="max-w-full min-w-0 shrink-0" :line="asLine(row)" />
          <span v-if="colorText(asLine(row))" class="truncate" :title="colorText(asLine(row))">
            · {{ colorText(asLine(row)) }}
          </span>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="需求" min-width="108" align="right">
      <template #default="{ row }">
        <PurchaseQuantitySources
          v-if="asLine(row).task_line.source_snapshot.source_contributions?.length"
          :contributions="asLine(row).task_line.source_snapshot.source_contributions!"
        >
          {{ demandText(asLine(row).task_line) }}
        </PurchaseQuantitySources>
        <template v-else>{{ demandText(asLine(row).task_line) }}</template>
        <small v-if="orderedText(asLine(row).task_line)" class="block text-12px text-secondary">
          {{ orderedText(asLine(row).task_line) }}
        </small>
      </template>
    </ElTableColumn>
    <ElTableColumn label="本次数量" width="132" class-name="is-editable">
      <template #default="{ row, $index }"><QuantityCell :line="asLine(row)" :index="$index" /></template>
    </ElTableColumn>
    <ElTableColumn label="供应商" min-width="164" class-name="is-editable">
      <template #default="{ row, $index }">
        <SupplierCell :line="asLine(row)" :index="$index" />
        <small v-if="supplierHint(asLine(row))" class="supplier-hint">{{ supplierHint(asLine(row)) }}</small>
      </template>
    </ElTableColumn>
    <ElTableColumn label="单价" width="150" class-name="is-editable">
      <template #default="{ row, $index }"><PriceCell :line="asLine(row)" :index="$index" /></template>
    </ElTableColumn>
    <ElTableColumn label="交期" width="132" class-name="is-editable">
      <template #default="{ row, $index }"><DeliveryCell :line="asLine(row)" :index="$index" /></template>
    </ElTableColumn>
    <ElTableColumn label="小计" width="100" align="right">
      <template #default="{ row }">
        <span class="tabular-nums" data-testid="line-subtotal">{{ subtotal(asLine(row)) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="116">
      <template #default="{ row }"><StatusTag class="line-status" v-bind="status(asLine(row))" /></template>
    </ElTableColumn>
    <ElTableColumn v-if="canEdit" width="86" align="right" fixed="right">
      <template #default="{ row }">
        <ElButton v-if="asLine(row).extra" link type="primary" :disabled="busy" @click="removeExtra(asLine(row))">
          先不买了
        </ElButton>
        <ElButton v-else link type="primary" :disabled="busy" @click="emit('skip', asLine(row))">这行不买</ElButton>
      </template>
    </ElTableColumn>
    <template #empty>
      <span v-if="!loading" class="block py-28px">没有待下单的行了。</span>
      <span v-else></span>
    </template>
  </ElTable>
</template>

<style scoped lang="scss">
.pending-table {
  :deep(.cell) {
    padding: 0 10px;
  }

  :deep(.el-table__body td.el-table__cell) {
    height: 52px;
    padding: 6px 0;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 16px;
  }

  :deep(.is-editable .cell) {
    padding: 0 6px;
  }

  // 智能体填的格子，改过就没有底色
  :deep(td.is-assistant-filled.el-table__cell) {
    --el-table-row-hover-bg-color: var(--erp-color-warning-soft);

    background: var(--erp-color-warning-soft);
  }

  :deep(.el-input-group__append) {
    padding: 0 6px;
    font-size: 12px;
  }

  :deep(.is-editable .el-input__wrapper),
  :deep(.is-editable .el-select__wrapper) {
    padding-right: 8px;
    padding-left: 8px;
  }
}

// 还差几样要全部看得见，写不下就折行
.line-status {
  overflow: visible;
  white-space: normal;
}

.supplier-hint {
  display: block;
  margin-top: 2px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 16px;
}
</style>
