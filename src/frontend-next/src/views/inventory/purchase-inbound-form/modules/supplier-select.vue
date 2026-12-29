<script setup lang="ts">
import { computed, ref } from 'vue';
import { matchesPinyinSearch } from '@/utils/pinyinSearch';
import type { SupplierOption } from '../use-receiving-pick';

/** 选供应商：下过单的、以前供过的排前面；打名字或拼音首字母都能找 */
const model = defineModel<string>({ required: true });
const props = defineProps<{ groups: { label: string; options: SupplierOption[] }[] }>();
const keyword = ref('');
const shown = computed(() =>
  props.groups
    .map(group => ({
      ...group,
      options: group.options.filter(item => matchesPinyinSearch(item.name, item.pinyin, keyword.value))
    }))
    .filter(group => group.options.length)
);
/** 筛选时选中的那家可能不在列表里，名字要自己带上 */
const selectedName = computed(
  () => props.groups.flatMap(group => group.options).find(item => item.id === model.value)?.name
);
const search = (value: string) => {
  keyword.value = value;
};
</script>

<template>
  <ElSelect
    v-model="model"
    filterable
    default-first-option
    :filter-method="search"
    no-match-text="没有这家供应商"
    no-data-text="没有这家供应商"
    @visible-change="search('')"
  >
    <template #label="{ label }">{{ selectedName || label }}</template>
    <ElOptionGroup v-for="group in shown" :key="group.label" :label="group.label">
      <ElOption v-for="item in group.options" :key="item.id" :label="item.name" :value="item.id" />
    </ElOptionGroup>
  </ElSelect>
</template>
