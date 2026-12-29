<script setup lang="ts">
import { computed, ref } from 'vue';
import type { StaffOption } from '@/types/businessPurchasing';
import { searchByPinyin } from './pinyin-search';

/** 选业务部的人，汉字和拼音首字母都能搜 */
const props = defineProps<{
  staff: StaffOption[];
  /** 已经选了、但不在名单里的人（离职或换了岗位），照样显示名字 */
  current?: { id: string; name: string } | null;
  label: string;
}>();
const selected = defineModel<string | null>({ required: true });
const keyword = ref('');

const options = computed(() => {
  const listed = searchByPinyin(props.staff, keyword.value, row => [row.name, row.alias]).map(row => ({
    id: row.id,
    text: row.alias ? `${row.name}（${row.alias}）` : row.name
  }));
  const { current } = props;
  if (!current || current.id !== selected.value || props.staff.some(row => row.id === current.id)) return listed;
  return [{ id: current.id, text: current.name }, ...listed];
});
const search = (text: string) => {
  keyword.value = text;
};
</script>

<template>
  <ElSelect
    v-model="selected"
    filterable
    clearable
    :filter-method="search"
    placeholder="请选择"
    :aria-label="label"
    @visible-change="search('')"
  >
    <ElOption v-for="row in options" :key="row.id" :label="row.text" :value="row.id" />
  </ElSelect>
</template>
