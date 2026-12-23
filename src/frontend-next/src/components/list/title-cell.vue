<script setup lang="ts">
/** 表格里两行显示的单元格：名称在上，补充说明在下 */
defineProps<{ title?: string | null; note?: string | null }>();
</script>

<template>
  <div class="py-5px leading-18px">
    <strong class="block font-500">{{ title || '—' }}</strong>
    <span v-if="note" class="block text-12px text-secondary">{{ note }}</span>
  </div>
</template>
