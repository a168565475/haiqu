<script setup lang="ts">
import { computed } from 'vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { useFloatingBox } from '@/hooks/use-floating-box';
import { localStg } from '@/utils/storage';
import answered from '@/assets/assistant/answered.svg';
import idle from '@/assets/assistant/idle.svg';
import offline from '@/assets/assistant/offline.svg';
import thinking from '@/assets/assistant/thinking.svg';

/** 聊天窗收起后留下的小助手：点一下打开，可以拖到别处 */
const assistant = useAssistantStore();

const SIZE = 56;
const { style, drag, wasDragged } = useFloatingBox({
  saved: localStg.get('assistantMascot'),
  // 高一点，不压着页面底部的翻页和保存按钮
  initial: { right: 24, bottom: 80, width: SIZE, height: SIZE },
  min: { width: SIZE, height: SIZE },
  save: box => localStg.set('assistantMascot', box)
});

const looks = {
  idle: { picture: idle, note: '' },
  thinking: { picture: thinking, note: '，正在想' },
  answered: { picture: answered, note: '，有新回答' },
  offline: { picture: offline, note: '，现在不能用' }
};
const state = computed<keyof typeof looks>(() => {
  if (!assistant.usable) return 'offline';
  if (assistant.activeTurn) return 'thinking';
  return assistant.unread ? 'answered' : 'idle';
});
const label = computed(() => `打开智能体${looks[state.value].note}`);

function open() {
  if (!wasDragged()) assistant.opened = true;
}
</script>

<template>
  <button
    type="button"
    class="assistant-mascot"
    :class="`is-${state}`"
    :style="style"
    :aria-label="label"
    :title="label"
    data-testid="assistant-mascot"
    @pointerdown="drag"
    @click="open"
  >
    <img :src="looks[state].picture" alt="" draggable="false" />
  </button>
</template>

<style scoped lang="scss">
.assistant-mascot {
  position: fixed;
  z-index: var(--erp-layer-chat);
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: none;
  cursor: pointer;
  filter: drop-shadow(0 4px 10px color-mix(in srgb, var(--erp-shadow-color) 24%, transparent));
  touch-action: none;

  img {
    width: 100%;
    height: 100%;
    transition: transform 0.18s ease-out;
  }

  &:hover img {
    transform: translateY(-2px);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-brand);
    outline-offset: 2px;
  }

  &.is-thinking img {
    animation: nod 1.6s ease-in-out infinite;
  }

  &.is-answered img {
    animation: hop 0.5s ease-out 2;
  }
}

@keyframes nod {
  50% {
    transform: translateY(2px) rotate(-3deg);
  }
}

@keyframes hop {
  40% {
    transform: translateY(-6px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .assistant-mascot img {
    animation: none !important;
    transition: none;
  }
}

@media print {
  .assistant-mascot {
    display: none;
  }
}
</style>
