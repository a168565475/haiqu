<script setup lang="ts">
import { vGlassSpotlight } from '@/directives/glassSpotlight';

/** 详情和表单页里的一块内容：标题在上，右侧可放说明或按钮 */
withDefaults(defineProps<{ title: string; note?: string; flush?: boolean }>(), { note: '', flush: false });
defineSlots<{ actions?: () => unknown; default: () => unknown }>();
</script>

<template>
  <section
    v-glass-spotlight
    class="min-w-0 border-1 border-line rounded-8px border-solid bg-surface"
    :aria-label="title"
  >
    <header class="min-h-44px flex-y-center flex-wrap gap-x-12px gap-y-4px px-16px py-6px">
      <h2 class="text-15px font-600 leading-24px">{{ title }}</h2>
      <span v-if="note" class="text-secondary">{{ note }}</span>
      <div class="ml-auto flex-y-center gap-8px"><slot name="actions" /></div>
    </header>
    <div :class="flush ? 'border-t-1 border-line border-solid' : 'px-16px pb-16px'"><slot /></div>
  </section>
</template>
