<script setup lang="ts">
import { QuestionFilled } from '@element-plus/icons-vue';

/** 问号，鼠标放上去看怎么填 */
defineProps<{ about: string }>();
</script>

<template>
  <ElTooltip placement="top" effect="light">
    <button type="button" class="hint" :aria-label="`${about}怎么填`">
      <ElIcon :size="14"><QuestionFilled /></ElIcon>
    </button>
    <template #content>
      <div class="max-w-320px text-13px leading-22px"><slot /></div>
    </template>
  </ElTooltip>
</template>

<style scoped>
.hint {
  display: inline-grid;
  margin-left: 4px;
  color: var(--erp-color-text-secondary);
  background: transparent;
  cursor: help;
  vertical-align: middle;
  place-items: center;
}
</style>
