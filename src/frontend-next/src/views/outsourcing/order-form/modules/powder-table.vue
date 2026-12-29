<script setup lang="ts">
import { computed } from 'vue';
import { textSpans } from '@/utils/mergedCells';
import MergedCell from '@/components/common/MergedCell.vue';
import OutsourcingFactoryOptionLabel from '@/components/outsourcing/OutsourcingFactoryOptionLabel.vue';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import { useTubeOrderFormContext } from '../form-context';
import type { PowderPlanRow } from '../use-powder-lines';
import PlanGrid from './plan-grid.vue';

/** 喷塑几款同单：同一种管材一行，填合计后按各款需求分配 */
const {
  powderColumns,
  powderGroups,
  powderCellText,
  powderFactories,
  changePowderTotal,
  changePowderFactory,
  changePowderDate,
  changePowderPriceUnit,
  changePowderPrice,
  rowDisabled,
  lineDate,
  focusNextPrice
} = useTubeOrderFormContext();

/** 材质、形状和颜色上下一样就合成一格 */
const mergedKeys = ['material', 'shape', 'raw_color', 'spray_color'];
const spans = computed(() =>
  textSpans(
    powderGroups.value,
    powderColumns.value.map(({ key }) =>
      mergedKeys.includes(key) ? ([key, (line: PowderPlanRow) => powderCellText(line, key)] as const) : null
    )
  )
);

const disabled = (line: PowderPlanRow) => rowDisabled(line.first.row, line.first.group);
const rowKey = (line: PowderPlanRow) => line.first.group.id + line.first.row.component_identity;
</script>

<template>
  <PlanGrid class="powder-grid" :columns="powderColumns" label="喷塑合计">
    <tbody>
      <tr v-for="(line, index) in powderGroups" :key="rowKey(line)">
        <MergedCell
          v-for="column in powderColumns"
          :key="column.key"
          :span="spans[index]?.[column.key]"
          :class="{ num: column.num }"
        >
          <ProcessingMaterialDetails
            v-if="column.key === 'part_name'"
            :materials="line.first.row"
            :alternatives="line.rows"
          >
            <strong class="font-500">{{ powderCellText(line, column.key) }}</strong>
          </ProcessingMaterialDetails>
          <ElInput
            v-else-if="column.key === 'quantity'"
            :model-value="line.total ? String(line.total) : ''"
            inputmode="numeric"
            :disabled="disabled(line)"
            :aria-label="`${line.first.row.part_name}合计支数`"
            @update:model-value="changePowderTotal(line, $event)"
          >
            <template #suffix>支</template>
          </ElInput>
          <ElSelect
            v-else-if="column.key === 'factory'"
            :model-value="line.first.row.factoryId"
            :disabled="disabled(line)"
            :aria-label="`${line.first.row.part_name}合计加工厂`"
            filterable
            clearable
            placeholder="选择加工厂"
            @update:model-value="changePowderFactory(line, $event)"
          >
            <ElOption
              v-for="factory in powderFactories(line)"
              :key="factory.id"
              :value="factory.id"
              :label="factory.name"
            >
              <OutsourcingFactoryOptionLabel :factory="factory" />
            </ElOption>
          </ElSelect>
          <ElDatePicker
            v-else-if="column.key === 'return_date'"
            :model-value="lineDate(line.first.row)"
            :disabled="disabled(line)"
            :aria-label="`${line.first.row.part_name}合计预计回货日期`"
            type="date"
            value-format="YYYY-MM-DD"
            @update:model-value="changePowderDate(line, $event)"
          />
          <ElSelect
            v-else-if="column.key === 'price_unit'"
            :model-value="line.first.row.priceUnit"
            :disabled="disabled(line)"
            :aria-label="`${line.first.row.part_name}合计计价方式`"
            @update:model-value="changePowderPriceUnit(line, $event)"
          >
            <ElOption label="按㎡" value="SQUARE_METER" />
            <ElOption label="按支" value="PIECE" />
          </ElSelect>
          <ElInput
            v-else-if="column.key === 'unit_price'"
            class="line-price"
            :model-value="line.first.row.unitPrice"
            inputmode="decimal"
            :disabled="disabled(line)"
            :aria-label="`${line.first.row.part_name}合计加工单价`"
            placeholder="填写单价"
            @keydown.enter="focusNextPrice"
            @update:model-value="changePowderPrice(line, $event)"
          >
            <template #suffix>元/{{ line.first.row.priceUnit === 'SQUARE_METER' ? '㎡' : '支' }}</template>
          </ElInput>
          <b
            v-else-if="column.key === 'max_quantity'"
            :class="Number(line.first.row.max_quantity) ? 'text-primary' : 'muted'"
          >
            {{ powderCellText(line, column.key) }}
          </b>
          <b
            v-else-if="column.key === 'purchase_reference'"
            class="purchase-reference font-500"
            :title="line.purchase?.conversion_note || '暂无采购入库参考数据'"
          >
            {{ powderCellText(line, column.key) }}
          </b>
          <template v-else>{{ powderCellText(line, column.key) }}</template>
        </MergedCell>
      </tr>
    </tbody>
  </PlanGrid>
</template>

<style scoped lang="scss">
.powder-grid {
  min-height: 160px;
  flex: 1 1 160px;
  border-top: 1px solid var(--erp-color-border);
}

.purchase-reference {
  cursor: help;
}
</style>
