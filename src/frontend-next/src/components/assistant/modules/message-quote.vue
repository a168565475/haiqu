<script setup lang="ts">
import { formatDateTime } from '@/utils/format';

/** 他正接着问的那条消息 */
defineProps<{ title: string; body: string; source: string; at: string }>();
</script>

<template>
  <section class="quote" aria-label="接着问的消息">
    <header class="flex items-baseline gap-8px">
      <strong class="min-w-0 flex-1 font-600">{{ title }}</strong>
      <span class="flex-none text-12px text-secondary">{{ source }}</span>
    </header>
    <p v-if="body" class="whitespace-pre-wrap">{{ body }}</p>
    <footer class="flex items-center gap-8px text-12px text-secondary">
      <time :datetime="at">{{ formatDateTime(at) }}</time>
      <slot />
    </footer>
  </section>
</template>

<style scoped lang="scss">
.quote {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-subtle);
  overflow-wrap: anywhere;
}
</style>
