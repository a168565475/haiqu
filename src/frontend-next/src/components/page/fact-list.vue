<script setup lang="ts">
/** 只读资料：标签在左、内容在右，窄处自动换行。没有内容的显示为“—” */
withDefaults(defineProps<{ facts: Array<{ label: string; value?: string | number | null }>; labelWidth?: number }>(), {
  labelWidth: 72
});
</script>

<template>
  <dl class="flex-col gap-8px">
    <div v-for="fact in facts" :key="fact.label" class="flex gap-12px">
      <dt class="shrink-0 text-secondary" :style="{ width: `${labelWidth}px` }">{{ fact.label }}</dt>
      <dd class="min-w-0 flex-1 whitespace-pre-wrap break-words">
        {{ fact.value === null || fact.value === undefined || fact.value === '' ? '—' : fact.value }}
      </dd>
    </div>
  </dl>
</template>
