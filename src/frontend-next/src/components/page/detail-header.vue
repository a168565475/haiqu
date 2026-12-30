<script setup lang="ts">
import type { StatusTone } from '@/components/list/status-tone';
import StatusTag from '@/components/list/status-tag.vue';

/** 详情页头部：单号、状态、关键字段和操作 */
defineProps<{
  title: string;
  status?: { label: string; tone: StatusTone };
  facts?: Array<{ label: string; value: string }>;
}>();
/** 默认插槽放在关键字段下面，比如流程 */
defineSlots<{ actions?: () => unknown; default?: () => unknown }>();
</script>

<template>
  <header class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px">
    <div class="min-h-32px flex-y-center gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ title }}</h1>
      <StatusTag v-if="status" v-bind="status" />
      <div class="ml-auto flex gap-8px"><slot name="actions" /></div>
    </div>
    <dl v-if="facts?.length" class="mt-8px flex flex-wrap gap-x-32px gap-y-4px">
      <div v-for="fact in facts" :key="fact.label" class="flex gap-8px">
        <dt class="text-secondary">{{ fact.label }}</dt>
        <dd>{{ fact.value }}</dd>
      </div>
    </dl>
    <slot />
  </header>
</template>
