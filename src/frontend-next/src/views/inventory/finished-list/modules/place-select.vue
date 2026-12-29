<script setup lang="ts">
import { computed, ref } from 'vue';
import type { PlaceOption } from '../use-off-task-form';

/** 库位有几百个，打开时才列出来 */
const model = defineModel<string>({ required: true });
const props = defineProps<{ places: PlaceOption[] }>();
const opened = ref(false);
const keyword = ref('');
const shown = computed(() => {
  if (!opened.value) return [];
  const text = keyword.value.trim().toLowerCase();
  return props.places.filter(item => item.label.toLowerCase().includes(text));
});
const selected = computed(() => props.places.find(item => item.id === model.value)?.label);

const search = (value: string) => {
  keyword.value = value;
};
function toggle(value: boolean) {
  opened.value = value;
  keyword.value = '';
}
</script>

<template>
  <ElSelect
    v-model="model"
    filterable
    default-first-option
    :filter-method="search"
    placeholder="选库位"
    no-match-text="没有这个库位"
    no-data-text="没有这个库位"
    @visible-change="toggle"
  >
    <template #label="{ label }">{{ selected || label }}</template>
    <ElOption v-for="item in shown" :key="item.id" :label="item.label" :value="item.id" />
  </ElSelect>
</template>
