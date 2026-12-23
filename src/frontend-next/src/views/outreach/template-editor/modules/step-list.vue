<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import { injectTemplateEditor } from '../use-template-editor';

/** 左侧选第几封，并标出哪封还有问题 */
const { detail, steps, position, select, stepErrorCount } = injectTemplateEditor();
</script>

<template>
  <PagePanel v-if="detail" :title="`${detail.day_offsets.length} 封信`">
    <div class="flex-col gap-4px">
      <button
        v-for="item in steps"
        :key="item.number"
        type="button"
        class="step"
        :class="{ 'is-active': item.number === position.step }"
        :aria-pressed="item.number === position.step"
        @click="select({ step: item.number })"
      >
        <strong class="font-600">第 {{ item.number }} 封</strong>
        <span class="text-12px text-secondary">第 {{ item.day }} 天发</span>
        <span v-if="stepErrorCount(item.number)" class="ml-auto text-12px text-danger">
          {{ stepErrorCount(item.number) }} 个问题
        </span>
        <span v-else class="ml-auto text-12px text-success">完整</span>
      </button>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.step {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: var(--erp-radius-control);
  color: inherit;
  background: transparent;
  font: inherit;
  text-align: left;
  cursor: pointer;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-active {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
  }
}
</style>
