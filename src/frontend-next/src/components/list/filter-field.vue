<script setup lang="ts">
defineProps<{ label: string }>();
</script>

<template>
  <div class="min-w-0 flex-col gap-4px" role="group" :aria-label="label">
    <span class="text-secondary" aria-hidden="true">{{ label }}</span>
    <slot />
  </div>
</template>
