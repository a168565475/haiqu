<script setup lang="ts">
defineProps<{ label: string }>();
</script>

<template>
  <label class="min-h-32px flex-y-center justify-between gap-12px text-14px">
    <span>{{ label }}</span>
    <slot />
  </label>
</template>
