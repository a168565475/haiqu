<script setup lang="ts">
/** 两行单元格：主要内容在上，补充内容在下 */
defineProps<{ main: string; sub: string }>();
</script>

<template>
  <div>{{ main }}</div>
  <div class="text-secondary">{{ sub }}</div>
</template>
