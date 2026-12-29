<script setup lang="ts">
import { computed } from 'vue';
import { formatOutsourcingMoney, outsourcingLineAmount, outsourcingLineArea } from '@/utils/outsourcingPrices';
import { sumPowderCounts } from '@/utils/powderGroups';
import type { CellSpan } from '@/utils/mergedCells';
import MergedCell from '@/components/common/MergedCell.vue';
import ComponentSourceMaterials from '@/components/outsourcing/ComponentSourceMaterials.vue';
import FabricPlanColors from '@/components/outsourcing/FabricPlanColors.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import { cellText, legacySourceText, numberText } from '../plan-text';
import type { LineGroup, PlanColumn, PlanLine } from '../plan-types';
import PlanEditor from './plan-editor.vue';
import ProductCell from './product-cell.vue';

const props = defineProps<{ line: PlanLine; group: LineGroup; column: PlanColumn; span?: CellSpan }>();
const { mixedBomFormats, sewingPlan, rowUnit, rowDisabled, internalPart, selectSewingPart } = useTubeOrderFormContext();

const editableKeys = ['select_piece', 'quantity', 'factory', 'return_date', 'price_unit', 'unit_price'];
const row = computed(() => props.line.row);
const fabric = computed(() => props.line.fabric);
const merged = computed(() => (fabric.value && fabric.value.members.length > 1 ? fabric.value : null));

const amountText = computed(() => {
  const { quantity, unitPrice, priceUnit, unit_area_sqm: area } = row.value;
  const planned = fabric.value ? fabric.value.quantity : quantity.trim();
  if (!planned || internalPart(row.value, props.group.context)) return '—';
  return formatOutsourcingMoney(
    fabric.value ? fabric.value.amount : outsourcingLineAmount(quantity, unitPrice, priceUnit, area)
  );
});
const bomReference = computed(() =>
  fabric.value ? sumPowderCounts(fabric.value.rows.map(item => item.max_quantity)) : row.value.max_quantity
);
const purchase = computed(() => {
  const missing = '暂无采购入库参考数据';
  if (!merged.value) {
    const reference = row.value.purchase_reference;
    return { quantity: reference?.quantity, note: reference?.conversion_note || missing };
  }
  const { members, rows } = merged.value;
  return {
    quantity: sumPowderCounts(
      rows.map(item => (item.purchase_reference?.unit === '套' ? item.purchase_reference.quantity : null))
    ),
    note: members
      .map(
        member =>
          `${member.group.product?.product_color_display} · ${member.row.purchase_reference?.conversion_note || missing}`
      )
      .join('\n')
  };
});

function toggleSewing(event: Event) {
  const { checked } = event.target as HTMLInputElement;
  const members = fabric.value?.members ?? [{ row: row.value, group: props.group }];
  members.forEach(member => selectSewingPart(member.row, checked, member.group.context));
}
</script>

<template>
  <MergedCell
    :span="span"
    :class="{ num: column.num }"
    :title="column.key === 'max_quantity' && row.blockers.length ? row.blockers.join('；') : undefined"
  >
    <ProductCell v-if="column.key === 'product_label'" :product="group.product" :fabric="fabric" />
    <template v-else-if="column.key === 'product_color'">
      <FabricPlanColors v-if="fabric" :colors="fabric.colors" label="产品颜色" :unit="rowUnit(row)" />
      <template v-else>{{ group.product?.product_color_display || '颜色未填' }}</template>
    </template>
    <template v-else-if="fabric && column.key === 'order_required'">{{ numberText(fabric.demand) }}</template>
    <template v-else-if="column.legacyOnly && group.context?.part_flow">—</template>
    <PlanEditor v-else-if="editableKeys.includes(column.key)" :line="line" :group="group" :field="column.key" />
    <template v-else-if="column.key === 'unit_area_sqm'">
      {{ formatOutsourcingMoney(outsourcingLineArea(row.quantity, row.unit_area_sqm), '—') }}㎡
    </template>
    <template v-else-if="column.key === 'planned_amount'">{{ amountText }}</template>
    <b v-else-if="column.key === 'max_quantity'" :class="fabric || Number(row.max_quantity) ? 'text-primary' : 'muted'">
      {{ numberText(bomReference) }}
    </b>
    <b v-else-if="column.key === 'purchase_reference'" class="purchase-reference font-500" :title="purchase.note">
      {{ numberText(purchase.quantity) }}
    </b>
    <template v-else-if="column.key === 'unit'">{{ rowUnit(row) }}</template>
    <template v-else-if="mixedBomFormats && !group.context?.part_flow && column.sourceField">
      {{ legacySourceText(row, column.sourceField) }}
    </template>
    <template v-else-if="sewingPlan && fabric && column.key === 'specification'">{{ fabric.specification }}</template>
    <ComponentSourceMaterials
      v-else-if="column.sourceField"
      :sources="sewingPlan && fabric ? fabric.sources : row.component_source_materials"
      :field="column.sourceField"
    />
    <div v-else-if="column.key === 'part_name'" class="flex-y-center gap-6px">
      <input
        v-if="sewingPlan"
        type="checkbox"
        class="sewing-part-check"
        :aria-label="`选择${row.part_name}车缝`"
        :checked="(fabric?.quantity ?? Number(row.quantity)) > 0"
        :disabled="rowDisabled(row, group) || !(fabric?.demand ?? Number(row.order_required))"
        @change="toggleSewing"
      />
      <ProcessingMaterialDetails :materials="fabric?.materials || row" :alternatives="fabric?.rows">
        <strong class="font-500">{{ row.part_name }}</strong>
      </ProcessingMaterialDetails>
    </div>
    <template v-else>{{ cellText(row, column.key) }}</template>
  </MergedCell>
</template>

<style scoped lang="scss">
.sewing-part-check {
  width: 16px;
  height: 16px;
  flex: none;
  accent-color: var(--erp-color-brand);
}

.purchase-reference {
  cursor: help;
}
</style>
