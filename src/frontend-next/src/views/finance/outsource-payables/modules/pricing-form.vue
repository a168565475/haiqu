<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import type { OutsourcePayableDetail } from '@/types/financeOutsourcePayables';
import FactGrid from '../../shared/fact-grid.vue';
import type { OutsourceDetailState } from '../use-outsource-detail';

/** 加工费核价：单价、单支面积和加工厂；有旧账凭证的填已覆盖的数量和金额 */
const props = defineProps<{ detail: OutsourcePayableDetail; state: OutsourceDetailState }>();
const {
  form,
  factories,
  factoryError,
  loadingFactories,
  coverage,
  editing,
  byArea,
  mayEditFactory,
  mayEditArea,
  saving,
  stale,
  loadFactories
} = props.state;

const facts = computed(() => {
  const row = props.detail;
  return [
    {
      label: row.adjustment_of_id ? '本次调整数量' : '来源数量',
      value: `${compactDecimal(row.quantity)} ${row.unit}`
    },
    { label: '计价单位', value: `元/${byArea.value ? '㎡' : row.unit}` },
    { label: '参考单价', value: compactDecimal(row.reference_unit_price) },
    ...(byArea.value && !(editing.value && mayEditArea.value)
      ? [{ label: '单支面积（㎡）', value: compactDecimal(row.unit_area_sqm) }]
      : []),
    ...(editing.value ? [] : [{ label: '核定单价', value: compactDecimal(row.unit_price) }])
  ];
});
const coverageFacts = computed(() => [
  { label: '原凭证号及行号', value: props.detail.coverage_reference },
  { label: `已覆盖数量（${props.detail.unit}）`, value: compactDecimal(props.detail.coverage_quantity) },
  { label: '已覆盖金额（元）', value: props.detail.coverage_amount }
]);

function openFactories(visible: boolean) {
  if (visible) loadFactories('');
}
</script>

<template>
  <h3 class="text-14px font-600">加工费核价</h3>
  <FactGrid :facts="facts" />
  <ElForm v-if="editing" label-position="top" class="pricing-form" :disabled="saving || stale" @submit.prevent>
    <ElFormItem label="核定单价" required>
      <ElInput v-model="form.price" inputmode="decimal" aria-label="核定单价" />
    </ElFormItem>
    <ElFormItem v-if="byArea && mayEditArea" label="单支面积（㎡）" required>
      <ElInput v-model="form.area" inputmode="decimal" aria-label="单支面积" />
    </ElFormItem>
    <ElFormItem v-if="mayEditFactory" label="核实加工厂" required :error="factoryError">
      <ElSelect
        v-model="form.factory"
        aria-label="核实加工厂"
        filterable
        remote
        :remote-method="loadFactories"
        :loading="loadingFactories"
        @visible-change="openFactories"
      >
        <ElOption v-for="item in factories" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="旧账凭证" class="is-coverage">
      <ElCheckbox v-model="coverage">另有同一笔加工费的旧账凭证</ElCheckbox>
    </ElFormItem>
    <template v-if="coverage">
      <ElFormItem label="原凭证号及行号" required>
        <ElInput v-model="form.reference" aria-label="原凭证号及行号" />
      </ElFormItem>
      <ElFormItem :label="`已覆盖数量（${detail.unit}）`" required>
        <ElInput v-model="form.coveredQty" inputmode="numeric" placeholder="正整数" aria-label="已覆盖数量" />
      </ElFormItem>
      <ElFormItem label="已覆盖金额（元）" required>
        <ElInput v-model="form.coveredAmount" inputmode="decimal" aria-label="已覆盖金额" />
      </ElFormItem>
    </template>
  </ElForm>
  <FactGrid v-else-if="coverage" :facts="coverageFacts" />
</template>

<style scoped lang="scss">
.pricing-form {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 0 16px;
}
</style>
