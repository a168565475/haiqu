<script setup lang="ts">
import { cardClock } from '@/composables/useWorkbenchCardCache';

/** 嵌在企业微信工作台里的小卡片：企业微信给的高度固定 171px，内容不能超出 */
defineProps<{ title: string; savedAt: number | null }>();
</script>

<template>
  <main class="wecom-card" :aria-label="title">
    <header class="flex items-center justify-between gap-10px">
      <h1 class="text-17px font-600 leading-24px">{{ title }}</h1>
      <time v-if="savedAt" class="text-12px text-secondary" :datetime="new Date(savedAt).toISOString()">
        {{ cardClock(savedAt) }} 更新
      </time>
    </header>
    <slot />
  </main>
</template>

<style scoped lang="scss">
.wecom-card {
  display: flex;
  box-sizing: border-box;
  width: 100%;
  height: 171px;
  flex-direction: column;
  padding: 10px 14px;
  overflow: hidden;
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);

  :slotted(.metrics) {
    display: grid;
    flex: 1;
    align-items: center;
    gap: 8px;
    grid-auto-columns: minmax(0, 1fr);
    grid-auto-flow: column;
  }

  :slotted(.metrics a) {
    display: grid;
    min-width: 0;
    min-height: 44px;
    align-content: center;
    font-size: 13px;
    line-height: 18px;
  }

  :slotted(.metrics strong) {
    font-size: 28px;
    font-weight: 600;
    line-height: 34px;
  }
}

// 直接用浏览器打开时不必铺满整屏
@media (min-width: 680px) and (min-height: 360px) {
  .wecom-card {
    max-width: 480px;
    height: auto;
    min-height: 171px;
    margin: 32px auto;
    border: 1px solid var(--erp-color-border);
    border-radius: var(--erp-radius-surface);
  }
}
</style>
