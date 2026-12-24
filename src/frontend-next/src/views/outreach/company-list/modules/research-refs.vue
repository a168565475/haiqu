<script setup lang="ts">
import { computed } from 'vue';
import type { ResearchCard } from '@/types/outreach';

/** 一条结论的出处：有网址的能点开 */
const props = defineProps<{ ids: string[]; refs: ResearchCard['refs'] }>();

const links = computed(() => {
  const seen = new Set<string>();
  return props.ids.flatMap(id => {
    const source = props.refs[id];
    const key = source && (source.url || source.label);
    if (!key || seen.has(key)) return [];
    seen.add(key);
    return [{ id, ...source }];
  });
});
</script>

<template>
  <span v-if="links.length" class="ml-4px inline-flex flex-wrap gap-x-6px text-12px">
    <template v-for="link in links" :key="link.id">
      <a v-if="link.url" class="text-primary" :href="link.url" target="_blank" rel="noopener noreferrer">
        {{ link.label }}
      </a>
      <span v-else class="text-secondary">{{ link.label }}</span>
    </template>
  </span>
</template>
