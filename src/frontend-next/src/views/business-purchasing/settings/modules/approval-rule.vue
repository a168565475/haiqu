<script setup lang="ts">
import { computed } from 'vue';
import type { ApprovalField, ApprovalRule, ApprovalSetting, BuyerCompany } from '@/types/businessPurchasing';

/** 一个格子填什么：订单上的哪一项，或者固定的字；有选项的按款项或购货单位分别选 */
const props = defineProps<{ field: ApprovalField; setting: ApprovalSetting; buyers: BuyerCompany[] }>();
const rule = defineModel<ApprovalRule | undefined>();

const SPECIAL: Record<string, string> = {
  fixed: '每次都填一样的',
  by_kind: '定金和尾款分开选',
  by_buyer: '按购货单位分开选',
  me: '申请人本人',
  my_department: '申请人的部门',
  signed_contract: '盖章合同的图片'
};
const sources = computed(() =>
  (props.setting.allowed[props.field.component] ?? []).map(key => ({
    key,
    label: SPECIAL[key] ?? props.setting.sources.find(row => row.key === key)?.label ?? key
  }))
);
const cases = computed(() => {
  if (rule.value?.source === 'by_kind')
    return [
      { key: 'DEPOSIT', label: '定金' },
      { key: 'BALANCE', label: '尾款' }
    ];
  if (rule.value?.source === 'by_buyer')
    return props.buyers
      .filter(row => !row.is_disabled)
      .map(row => ({ key: row.id, label: row.short_name || row.full_name }));
  return [];
});
const choose = (source: string | undefined) => {
  rule.value = source ? { source, text: '', choices: {} } : undefined;
};
const change = (changes: Partial<ApprovalRule>) => {
  if (rule.value) rule.value = { ...rule.value, ...changes };
};
</script>

<template>
  <div class="flex flex-wrap items-center gap-8px">
    <ElSelect
      class="w-240px!"
      :model-value="rule?.source ?? ''"
      clearable
      placeholder="不填"
      :aria-label="`${field.name}填什么`"
      @update:model-value="choose"
    >
      <ElOption v-for="row in sources" :key="row.key" :label="row.label" :value="row.key" />
    </ElSelect>
    <template v-if="rule?.source === 'fixed'">
      <ElSelect
        v-if="field.options.length"
        class="w-180px!"
        :model-value="rule.text"
        placeholder="选一个"
        :aria-label="`${field.name}固定选`"
        @update:model-value="(text: string) => change({ text })"
      >
        <ElOption v-for="option in field.options" :key="option" :label="option" :value="option" />
      </ElSelect>
      <ElInput
        v-else
        class="w-240px!"
        :model-value="rule.text"
        maxlength="500"
        :aria-label="`${field.name}固定填`"
        @update:model-value="(text: string) => change({ text })"
      />
    </template>
    <label v-for="item in cases" :key="item.key" class="flex-y-center gap-4px">
      {{ item.label }}
      <ElSelect
        class="w-150px!"
        :model-value="rule?.choices?.[item.key] ?? ''"
        placeholder="选一个"
        :aria-label="`${field.name}${item.label}选`"
        @update:model-value="(option: string) => change({ choices: { ...rule?.choices, [item.key]: option } })"
      >
        <ElOption v-for="option in field.options" :key="option" :label="option" :value="option" />
      </ElSelect>
    </label>
  </div>
</template>
