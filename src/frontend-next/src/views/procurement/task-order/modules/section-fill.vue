<script setup lang="ts">
import { computed } from 'vue';
import { disablePastDeliveryDate } from '../../order-form/use-bulk-terms';
import { categoryOf } from '../task-lines';
import type { SectionRow } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';

/** 分类标题行：选一次，填到这个分类的每一行。各行一样时显示这个值，不一样就空着 */
const props = defineProps<{ section: SectionRow; field: 'supplier_id' | 'delivery_date' }>();
const { canWriteLines, options, supplierName, rejoinTerm } = useTaskOrderContext();

const value = computed({
  get: () => {
    const [first, ...rest] = props.section.lines.map(line => line[props.field]);
    return rest.every(item => item === first) ? first : '';
  },
  set: next => {
    if (!next) return;
    rejoinTerm(props.field, props.section.lines);
    for (const line of props.section.lines) line[props.field] = next;
  }
});

/** 能供这个分类的供应商；跟着整套挪过来的料不算，免得一家都选不出 */
const suppliers = computed(() => {
  const own = props.section.lines.filter(line => categoryOf(line) === props.section.title);
  const needed = new Set(own.flatMap(line => line.suggested_supplier_category ?? []));
  return options.value.suppliers.filter(supplier =>
    [...needed].every(category => supplier.supplier_categories.includes(category))
  );
});
</script>

<template>
  <ElSelect
    v-if="field === 'supplier_id'"
    v-model="value"
    filterable
    :persistent="false"
    :aria-label="`统一设置${section.title}供应商`"
    placeholder="选择供应商"
    no-data-text="没有能供这个分类的供应商"
    :disabled="!canWriteLines"
  >
    <template #label="{ value: id, label }">{{ supplierName(id) || label }}</template>
    <ElOption v-for="supplier in suppliers" :key="supplier.id" :label="supplier.supplier_name" :value="supplier.id" />
  </ElSelect>
  <ElDatePicker
    v-else
    v-model="value"
    class="w-full!"
    type="date"
    value-format="YYYY-MM-DD"
    :clearable="false"
    :aria-label="`统一设置${section.title}交期`"
    placeholder="选择交期"
    :disabled-date="disablePastDeliveryDate"
    :disabled="!canWriteLines"
  />
</template>
