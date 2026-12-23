<script setup lang="ts">
import type { LabeledLine } from '../sewing-display';

/** 一格里几行同类数字：短名称在左，内容在右，放不下时悬停看全 */
defineProps<{ lines: LabeledLine[]; alignEnd?: boolean }>();
</script>

<template>
  <div class="text-12px leading-20px">
    <div v-for="item in lines" :key="item.label" class="flex gap-6px">
      <span class="shrink-0 text-secondary">{{ item.label }}</span>
      <span class="min-w-0 ellipsis-text" :class="{ 'ml-auto': alignEnd }" :title="item.text">{{ item.text }}</span>
    </div>
  </div>
</template>
