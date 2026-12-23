<script setup lang="ts">
import type { Component } from 'vue';

/** notice：没有内容可显示时的说明，例如没有权限、暂无记录 */
defineProps<{ title: string; icon: Component; period?: string; notice?: string }>();
</script>

<template>
  <section class="board-panel" :aria-label="title">
    <header>
      <component :is="icon" class="panel-icon" aria-hidden="true" />
      <h2>{{ title }}</h2>
      <span v-if="period" class="panel-period">{{ period }}</span>
      <i class="panel-rule"></i>
      <slot name="header" />
    </header>
    <div class="panel-body">
      <p v-if="notice" class="panel-notice" role="status">{{ notice }}</p>
      <slot v-else />
    </div>
  </section>
</template>

<style scoped lang="scss">
.board-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: linear-gradient(145deg, rgb(18 38 64 / 86%), rgb(9 20 38 / 88%));
  border: 1px solid rgb(53 84 124 / 62%);
  border-radius: 13px;
  box-shadow: inset 0 1px rgb(178 217 255 / 7%);
}

header {
  display: flex;
  flex: 0 0 46px;
  align-items: center;
  gap: 10px;
  padding: 0 18px;
}

h2 {
  margin: 0;
  color: var(--board-text);
  font-size: 17px;
  font-weight: 500;
  letter-spacing: 0.5px;
}

.panel-icon {
  width: 18px;
  height: 18px;
  color: var(--board-cyan);
}

.panel-period {
  color: var(--board-muted);
  font-size: 13px;
}

.panel-rule {
  flex: 1;
  height: 1px;
  background: linear-gradient(90deg, rgb(55 104 145 / 60%), transparent);
}

.panel-body {
  position: relative;
  flex: 1;
  min-height: 0;
  padding: 0 18px 14px;
}

.panel-notice {
  display: grid;
  place-items: center;
  height: 100%;
  margin: 0;
  color: var(--board-muted);
}
</style>
