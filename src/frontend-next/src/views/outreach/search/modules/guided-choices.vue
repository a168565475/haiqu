<script setup lang="ts">
import { computed } from 'vue';
import type { OutreachChoice } from '@/types/outreach';

type Choice = OutreachChoice & { group?: string };

/** 客户痛点按哪类客户分组；搜索方向不分组 */
const props = withDefaults(defineProps<{ options: Choice[]; maxTags?: number }>(), { maxTags: 2 });
const model = defineModel<string[]>({ required: true });

const groups = computed(() => {
  const result = new Map<string, Choice[]>();
  props.options.forEach(option => {
    const name = option.group ?? '';
    result.set(name, [...(result.get(name) ?? []), option]);
  });
  return [...result];
});
</script>

<template>
  <ElSelect v-model="model" multiple collapse-tags collapse-tags-tooltip :max-collapse-tags="maxTags">
    <template v-for="[name, items] in groups" :key="name">
      <ElOptionGroup v-if="name" :label="name">
        <ElOption v-for="item in items" :key="item.value" :label="item.label" :value="item.value" />
      </ElOptionGroup>
      <template v-else>
        <ElOption v-for="item in items" :key="item.value" :label="item.label" :value="item.value" />
      </template>
    </template>
  </ElSelect>
</template>
