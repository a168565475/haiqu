<script setup lang="ts">
import { formatOutsourcingMoney, outsourcingLineAmount, outsourcingLineArea } from '@/utils/outsourcingPrices';
import ComponentSourceMaterials from '@/components/outsourcing/ComponentSourceMaterials.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import { cellText, numberText } from '../plan-text';
import type { PlanEntry } from '../plan-types';
import PlanGrid from './plan-grid.vue';

const { confirmColumns, entered, partFlow, rowUnit, lineDate, internalPart, factoryName } = useTubeOrderFormContext();

function amountText(row: PlanEntry) {
  if (partFlow.value && internalPart(row)) return '—';
  return formatOutsourcingMoney(outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm));
}
function text(row: PlanEntry, key: string) {
  const bySquare = row.priceUnit === 'SQUARE_METER';
  switch (key) {
    case 'material':
    case 'fabric_material':
      return row[key] || '—';
    case 'factory':
      return factoryName(row.factoryId);
    case 'return_date':
      return lineDate(row);
    case 'quantity':
      return partFlow.value ? `${numberText(row.quantity)} ${rowUnit(row)}` : numberText(row.quantity);
    case 'line_area':
      return formatOutsourcingMoney(outsourcingLineArea(row.quantity, row.unit_area_sqm), '—');
    case 'price_unit':
      return bySquare ? '按㎡' : '按支';
    case 'unit_price':
      return `${formatOutsourcingMoney(row.unitPrice)} 元/${bySquare ? '㎡' : rowUnit(row)}`;
    case 'planned_amount':
      return amountText(row);
    default:
      return cellText(row, key);
  }
}
</script>

<template>
  <PlanGrid class="confirm-table" :columns="confirmColumns" label="本次提交的明细">
    <tbody>
      <tr v-for="row in entered" :key="row.component_identity">
        <td v-for="column in confirmColumns" :key="column.key" :class="{ num: column.num }">
          <ProcessingMaterialDetails v-if="column.key === 'part_name'" :materials="row">
            <strong class="font-500">{{ row.part_name }}</strong>
          </ProcessingMaterialDetails>
          <ComponentSourceMaterials
            v-else-if="column.sourceField"
            :sources="row.component_source_materials"
            :field="column.sourceField"
          />
          <template v-else>{{ text(row, column.key) }}</template>
        </td>
      </tr>
    </tbody>
  </PlanGrid>
</template>
