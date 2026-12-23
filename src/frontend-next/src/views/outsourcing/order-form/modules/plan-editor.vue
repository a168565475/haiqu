<script setup lang="ts">
import { computed } from 'vue';
import OutsourcingFactoryOptionLabel from '@/components/outsourcing/OutsourcingFactoryOptionLabel.vue';
import { useTubeOrderFormContext } from '../form-context';
import { numberText } from '../plan-text';
import type { LineGroup, PlanLine } from '../plan-types';

/** 一格可填写的内容；几款并成一行时同时改这几款 */
const props = defineProps<{ line: PlanLine; group: LineGroup; field: string }>();
const {
  printPieces,
  rowUnit,
  rowDisabled,
  internalPart,
  lineDate,
  changeQuantity,
  selectPartFactory,
  selectPrintPiece,
  focusNextPrice
} = useTubeOrderFormContext();

const row = computed(() => props.line.row);
const members = computed(() => props.line.fabric?.members ?? [{ row: props.line.row, group: props.group }]);
const mergedQuantity = computed(() =>
  props.line.fabric && members.value.length > 1 ? props.line.fabric.quantity : null
);
const disabled = computed(() => rowDisabled(row.value, props.group));
/** 本厂部位按整部位数量做，不单独填数量 */
const quantityDisabled = computed(() => disabled.value || internalPart(row.value, props.group.context));
/** 没勾选的裁片不填加工厂、日期和单价 */
const unselected = computed(() => printPieces.value && !row.value.quantity);

function toggleRowPiece(event: Event) {
  const { checked } = event.target as HTMLInputElement;
  members.value.forEach(member => selectPrintPiece(member.row, checked, member.group.factories));
}
function changeFactory(value: string) {
  members.value.forEach(member => selectPartFactory(member.row, value, member.group.context));
}
function changeDate(value: string | null) {
  members.value.forEach(member => {
    member.row.returnDate = value || '';
  });
}
function changePrice(value: string) {
  members.value.forEach(member => {
    member.row.unitPrice = value;
  });
}
</script>

<template>
  <input
    v-if="field === 'select_piece'"
    type="checkbox"
    class="piece-check"
    :checked="Boolean(row.quantity)"
    :disabled="disabled || Number(row.order_required) <= 0"
    :aria-label="`选择${row.part_name}丝印`"
    @change="toggleRowPiece"
  />
  <ElPopover
    v-else-if="field === 'quantity' && mergedQuantity !== null"
    trigger="click"
    placement="bottom"
    :width="285"
  >
    <template #reference>
      <ElButton link type="primary" :disabled="quantityDisabled" :aria-label="`${row.part_name}各色计划数量`">
        {{ numberText(mergedQuantity) }} {{ rowUnit(row) }}
      </ElButton>
    </template>
    <div class="flex-col gap-8px">
      <label v-for="member in members" :key="member.group.id" class="grid grid-cols-[1fr_112px] items-center gap-8px">
        <span>{{ member.group.product?.product_color_display }}</span>
        <ElInput
          :model-value="member.row.quantity"
          inputmode="numeric"
          :aria-label="`${member.group.product?.product_color_display}计划数量`"
          :disabled="quantityDisabled"
          @update:model-value="changeQuantity(member.row, $event, member.group.context)"
        >
          <template #suffix>{{ rowUnit(member.row) }}</template>
        </ElInput>
      </label>
    </div>
  </ElPopover>
  <ElInput
    v-else-if="field === 'quantity'"
    :model-value="row.quantity"
    :aria-label="`${row.part_name}外发${rowUnit(row)}数`"
    inputmode="numeric"
    :disabled="quantityDisabled"
    placeholder="0"
    @update:model-value="changeQuantity(row, $event, group.context)"
  >
    <template #suffix>{{ rowUnit(row) }}</template>
  </ElInput>
  <ElSelect
    v-else-if="field === 'factory'"
    :model-value="row.factoryId"
    :aria-label="`${row.part_name}加工厂`"
    :disabled="disabled || unselected"
    filterable
    clearable
    placeholder="选择加工厂"
    no-data-text="该工艺暂无加工厂，请先添加加工厂并关联该工艺"
    @update:model-value="changeFactory"
  >
    <ElOption v-for="factory in group.factories" :key="factory.id" :label="factory.name" :value="factory.id">
      <OutsourcingFactoryOptionLabel :factory="factory" />
    </ElOption>
  </ElSelect>
  <ElDatePicker
    v-else-if="field === 'return_date'"
    :model-value="unselected ? '' : lineDate(row)"
    :aria-label="`${row.part_name}预计回货日期`"
    :disabled="disabled || unselected"
    type="date"
    format="YYYY-MM-DD"
    value-format="YYYY-MM-DD"
    placeholder="选择日期"
    @update:model-value="changeDate"
  />
  <ElSelect
    v-else-if="field === 'price_unit'"
    :model-value="row.priceUnit"
    :aria-label="`${row.part_name}计价方式`"
    :disabled="disabled"
    @update:model-value="row.priceUnit = $event"
  >
    <ElOption label="按㎡" value="SQUARE_METER" />
    <ElOption label="按支" value="PIECE" />
  </ElSelect>
  <ElInput
    v-else
    class="line-price"
    :model-value="row.unitPrice"
    :aria-label="`${row.part_name}加工单价`"
    :disabled="disabled || unselected"
    inputmode="decimal"
    placeholder="填写单价"
    @keydown.enter="focusNextPrice"
    @update:model-value="changePrice"
  >
    <template #suffix>元/{{ row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row) }}</template>
  </ElInput>
</template>

<style scoped lang="scss">
.piece-check {
  width: 16px;
  height: 16px;
  accent-color: var(--erp-color-brand);
}
</style>
