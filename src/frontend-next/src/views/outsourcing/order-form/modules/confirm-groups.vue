<script setup lang="ts">
import FabricPlanColors from '@/components/outsourcing/FabricPlanColors.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import { numberText } from '../plan-text';
import type { LineGroup, PlanLine } from '../plan-types';
import PlanGrid from './plan-grid.vue';
import ProductCell from './product-cell.vue';

const { confirmColumns, confirmGroups, singlePrintPiece, rowUnit, lineDate } = useTubeOrderFormContext();

function text({ row, fabric }: PlanLine, group: LineGroup, key: string) {
  switch (key) {
    case 'parent_name':
      return row.parent_name || '—';
    case 'factory':
      return group.factories.find(item => item.id === row.factoryId)?.name;
    case 'return_date':
      return lineDate(row);
    case 'quantity':
      return `${fabric ? numberText(fabric.quantity) : row.quantity} ${rowUnit(row)}`;
    default:
      return `${row.unitPrice} 元/${row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row)}`;
  }
}
</script>

<template>
  <PlanGrid class="confirm-table" :columns="confirmColumns" label="本次提交的明细">
    <tbody
      v-for="group in confirmGroups"
      :key="group.id"
      class="product-lines"
      :class="{ 'is-single': singlePrintPiece }"
    >
      <tr v-for="line in group.lines" :key="line.row.component_identity">
        <td v-for="column in confirmColumns" :key="column.key" :class="{ num: column.num }">
          <ProductCell v-if="column.key === 'product_label'" :product="group.product" :fabric="line.fabric" />
          <template v-else-if="column.key === 'product_color'">
            <FabricPlanColors
              v-if="line.fabric"
              :colors="line.fabric.colors"
              label="产品颜色"
              :unit="rowUnit(line.row)"
            />
            <template v-else>{{ group.product?.product_color_display || '颜色未填' }}</template>
          </template>
          <template v-else-if="column.key === 'part_name'">
            <ProcessingMaterialDetails
              v-if="line.fabric"
              :materials="line.fabric.materials"
              :alternatives="line.fabric.rows"
            >
              {{ line.row.part_name }}
            </ProcessingMaterialDetails>
            <template v-else>{{ line.row.part_name }}</template>
          </template>
          <template v-else>{{ text(line, group, column.key) }}</template>
        </td>
      </tr>
    </tbody>
  </PlanGrid>
</template>
