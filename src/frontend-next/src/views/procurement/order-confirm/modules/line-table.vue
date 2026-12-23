<script setup lang="ts">
import { ref } from 'vue';
import { formatQuantity } from '@/utils/format';
import { materialAttributeFields } from '@/utils/materialAttributes';
import type { PurchaseOrderDetail, PurchaseOrderSupplierOption } from '@/types/purchaseOrder';
import PurchaseSetPriceCell from '../../PurchaseSetPriceCell.vue';
import {
  purchaseMaterialColor,
  purchaseMaterialName,
  purchaseMaterialSpecification
} from '../../purchaseMaterialDisplay';
import { syncSetTerm } from '../../purchaseSetPricing';
import { canSkipLines, isSkippedLine } from '../order-draft';
import { isWeightLine, lineAmount, purchasePriceUnit, suggestedWeight } from '../order-line';
import type { OrderLine } from '../order-line';
import QuantityCell from './quantity-cell.vue';

/** 供应商、交期、数量、单价直接在表格里改 */
const props = defineProps<{
  order: PurchaseOrderDetail;
  suppliers: PurchaseOrderSupplierOption[];
  suppliersLoading: boolean;
  suppliersReady: boolean;
  canEdit: boolean;
}>();
const emit = defineEmits<{ editSet: [line: OrderLine] }>();

const asLine = (row: unknown) => row as OrderLine;
const hoveredLineId = ref('');

const today = new Date();
today.setHours(0, 0, 0, 0);
const disabledPastDate = (date: Date) => date.getTime() < today.getTime();

function suggestedQuantity(line: OrderLine) {
  if (isWeightLine(line)) {
    const weight = suggestedWeight(props.order, line);
    return weight ? formatQuantity(weight, 'kg') : '待填写重量';
  }
  if (line.raw_bar_length_m) return formatQuantity(line.suggested_purchase_meters, '米');
  return formatQuantity(line.required_quantity, line.source_unit_text || '单位未识别');
}

const canUseSet = (line: OrderLine) =>
  Boolean(props.order.purchase_group_id && line.purchase_group_line_id && props.order.status === 'DRAFT');
const supplierName = (line: OrderLine, id: string) =>
  props.suppliers.find(supplier => supplier.id === id)?.supplier_name || line.supplier_name || '—';
const needsNewPrice = (line: OrderLine) =>
  Boolean(line.calculation_snapshot?.set_pricing_review) && !line.set_pricing && !Number(line.unit_price);
</script>

<template>
  <ElTable
    :data="order.lines"
    row-key="id"
    class="confirm-lines"
    @cell-mouse-enter="hoveredLineId = $event.id"
    @mouseleave="hoveredLineId = ''"
  >
    <ElTableColumn type="index" label="序号" width="56" align="center" />
    <ElTableColumn label="物料信息" min-width="160">
      <template #default="{ row }">
        <strong class="material-name block font-500">{{ purchaseMaterialName(asLine(row)) }}</strong>
        <span v-if="row.section_title" class="block text-12px text-secondary">{{ row.section_title }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="规格" min-width="112">
      <template #default="{ row }">
        <ElTooltip placement="top" :show-after="80" :visible="hoveredLineId === row.id">
          <template #content>
            <dl class="material-attributes min-w-180px flex-col gap-4px">
              <div v-for="field in materialAttributeFields(asLine(row))" :key="field.key" class="flex gap-8px">
                <dt class="min-w-48px shrink-0">{{ field.label }}</dt>
                <dd>{{ field.value }}</dd>
              </div>
            </dl>
          </template>
          <span>{{ purchaseMaterialSpecification(asLine(row)) }}</span>
        </ElTooltip>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="72">
      <template #default="{ row }">
        {{ purchaseMaterialColor(asLine(row), order.source_type === 'SAMPLE' ? row.color : undefined) }}
      </template>
    </ElTableColumn>
    <ElTableColumn label="建议采购量" width="104" align="right">
      <template #default="{ row }">
        <span class="suggested-quantity">{{ suggestedQuantity(asLine(row)) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="供应商" min-width="152">
      <template #default="{ row }">
        <ElSelect
          v-model="row.supplier_id"
          filterable
          clearable
          :aria-label="`第 ${row.line_number} 行供应商`"
          :loading="suppliersLoading"
          :disabled="!suppliersReady"
          :placeholder="suppliersLoading ? '正在加载供应商' : '请选择供应商'"
          @change="syncSetTerm(order.lines, asLine(row), 'supplier_id')"
        >
          <ElOption
            v-for="supplier in suppliers"
            :key="supplier.id"
            :value="supplier.id"
            :label="supplier.supplier_name"
          />
          <template #label="{ value }">{{ supplierName(asLine(row), value) }}</template>
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购交期" width="144">
      <template #default="{ row }">
        <ElDatePicker
          v-model="row.delivery_date"
          type="date"
          value-format="YYYY-MM-DD"
          format="YYYY-MM-DD"
          placeholder="选择交期"
          :aria-label="`第 ${row.line_number} 行采购交期`"
          :disabled-date="disabledPastDate"
          @change="syncSetTerm(order.lines, asLine(row), 'delivery_date')"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="实际采购数量" width="148">
      <template #default="{ row }">
        <QuantityCell
          :model-value="asLine(row)"
          :sample="order.source_type === 'SAMPLE'"
          :keep-input="canSkipLines(order)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购单价" width="184">
      <template #default="{ row }">
        <PurchaseSetPriceCell
          :line="asLine(row)"
          :unit="purchasePriceUnit(asLine(row))"
          :label="`第 ${row.line_number} 行采购单价`"
          :allow-set="canUseSet(asLine(row))"
          :disabled="!canEdit || Boolean(row.set_pricing && order.status !== 'DRAFT')"
          @input="row.unit_price = $event"
          @edit-set="emit('editSet', asLine(row))"
        />
        <span v-if="needsNewPrice(asLine(row))" class="block text-12px text-danger leading-18px">
          外供调整，请重选按套或填写单价
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购金额（元）" width="112" align="right">
      <template #default="{ row }">
        <span v-if="isSkippedLine(order, asLine(row))" class="line-amount text-secondary">本批不买</span>
        <strong v-else class="line-amount font-500">{{ lineAmount(asLine(row)) }}</strong>
      </template>
    </ElTableColumn>
    <template #empty>采购明细为空，请返回补充明细。</template>
  </ElTable>
</template>

<style scoped lang="scss">
.confirm-lines {
  :deep(.el-table__body td.el-table__cell) {
    padding: 6px 0;
  }

  :deep(.el-date-editor.el-input) {
    width: 100%;
  }

  :deep(.el-input-group__append) {
    padding: 0 8px;
  }
}
</style>
