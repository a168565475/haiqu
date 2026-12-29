<script setup lang="ts">
import { computed } from 'vue';
import { useWindowSize } from '@vueuse/core';
import { Close } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useAssistantTodosStore } from '@/store/modules/assistant-todos';
import { useFloatingBox } from '@/hooks/use-floating-box';
import { localStg } from '@/utils/storage';
import MascotFace from './mascot-face.vue';
import { useSleep } from './mood';
import type { Mood } from './mood';
import { useMascotTalk } from './use-mascot-talk';

/** 聊天窗收起后留下的小助手：点一下打开，可以拖到别处。有新的先跳，停下来再说一句话；右上角是等着办的件数 */
const assistant = useAssistantStore();
const messages = useAssistantMessagesStore();
const todos = useAssistantTodosStore();
const { hopping, line, run, hold, release } = useMascotTalk();
const { width } = useWindowSize();

const SIZE = 64;
const GAP = 10;
const { box, style, drag, wasDragged } = useFloatingBox({
  saved: localStg.get('assistantMascot'),
  // 高一点，不压着页面底部的翻页和保存按钮
  initial: { right: 24, bottom: 80, width: SIZE, height: SIZE },
  min: { width: SIZE, height: SIZE },
  save: value => localStg.set('assistantMascot', value)
});

const notes = {
  idle: '',
  thinking: '，正在想',
  answered: '，有新回答',
  unread: '，有新消息',
  offline: '，现在不能用'
};
const state = computed<keyof typeof notes>(() => {
  if (!assistant.usable) return 'offline';
  if (assistant.unread) return 'answered';
  if (messages.fresh.length) return 'unread';
  return assistant.activeTurn ? 'thinking' : 'idle';
});
const label = computed(() => `打开智能体${notes[state.value]}${todos.count ? `，有 ${todos.count} 件事等着办` : ''}`);
const rest = useSleep();
/** 平时会眨眼、会睡着；搭话的时候嘴在动 */
const mood = computed<Mood>(() => {
  if (state.value !== 'idle') return state.value;
  return line.value?.kind === 'hint' ? 'speaking' : rest.value;
});

/** 话说在屏幕宽的那一边 */
const bubbleStyle = computed(() => {
  const { right, bottom } = box.value;
  const onLeft = right + SIZE / 2 < width.value / 2;
  const side = onLeft ? { right: `${right + SIZE + GAP}px` } : { left: `${width.value - right + GAP}px` };
  return { ...side, bottom: `${bottom + SIZE / 2}px` };
});

function open() {
  if (wasDragged()) return;
  // 有新回答先看回答，不然有新消息就看消息
  if (state.value === 'unread') messages.show();
  else assistant.opened = true;
}
</script>

<template>
  <button
    type="button"
    class="assistant-mascot"
    :class="[`is-${state}`, { 'is-hopping': hopping }]"
    :style="style"
    :aria-label="label"
    :title="label"
    data-testid="assistant-mascot"
    @pointerdown="drag"
    @pointerenter="hold"
    @pointerleave="release"
    @click="open"
  >
    <MascotFace :mood="mood" />
    <span v-if="todos.count" class="mascot-count" aria-hidden="true" data-testid="assistant-count">
      {{ todos.count > 999 ? '999+' : todos.count }}
    </span>
  </button>
  <Transition name="talk">
    <div v-if="line" class="bubble" :style="bubbleStyle" role="status" @pointerenter="hold" @pointerleave="release">
      <button type="button" class="bubble-text" data-testid="assistant-bubble" @click="run">{{ line.text }}</button>
      <button
        v-if="line.off"
        type="button"
        class="bubble-off"
        aria-label="这一页不用再提"
        title="这一页不用再提"
        @click="line.off()"
      >
        <ElIcon :size="12"><Close /></ElIcon>
      </button>
    </div>
  </Transition>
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

  :deep(img) {
    width: 100%;
    height: 100%;
    transition: transform 0.18s ease-out;
  }

  &:hover :deep(img) {
    transform: translateY(-2px);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-brand);
    outline-offset: 2px;
  }

  /* 先跳两下，停住了才说话 */
  &.is-hopping :deep(img) {
    animation: hop 0.5s cubic-bezier(0.3, 0, 0.4, 1) 2;
  }
}

/* 和菜单角标一个样子 */
.mascot-count {
  position: absolute;
  top: -2px;
  right: -4px;
  min-width: 20px;
  padding: 0 6px;
  border-radius: 10px;
  color: #fff;
  background: var(--erp-color-danger);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 20px;
  text-align: center;
}

.bubble {
  position: fixed;
  z-index: var(--erp-layer-chat);
  display: flex;
  max-width: 260px;
  align-items: center;
  transform: translateY(50%);
  border: 1px solid var(--erp-color-border);
  border-radius: 12px;
  background: var(--erp-color-surface);
  box-shadow: 0 6px 20px color-mix(in srgb, var(--erp-shadow-color) 18%, transparent);
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 20px;
}

.bubble-text {
  display: -webkit-box;
  overflow: hidden;
  margin: 10px 14px;
  overflow-wrap: anywhere;
  text-align: left;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;

  &:hover {
    color: var(--erp-color-brand);
  }
}

.bubble-off {
  display: flex;
  flex: none;
  padding: 8px 10px 8px 0;
  color: var(--erp-color-text-secondary);

  &:hover {
    color: var(--erp-color-text-primary);
  }
}

.bubble button:focus-visible {
  border-radius: 4px;
  outline: 2px solid var(--erp-color-focus);
  outline-offset: 2px;
}

.talk-enter-active,
.talk-leave-active {
  transition:
    opacity 0.18s ease-out,
    transform 0.18s ease-out;
}

.talk-enter-from,
.talk-leave-to {
  opacity: 0;
  transform: translateY(50%) scale(0.96);
}

@keyframes hop {
  35% {
    transform: translateY(-16px) rotate(-3deg);
  }

  70% {
    transform: translateY(0) scale(1.04, 0.95);
  }
}

@media (prefers-reduced-motion: reduce) {
  .assistant-mascot :deep(img) {
    animation: none !important;
    transition: none;
  }
}

@media print {
  .assistant-mascot,
  .bubble {
    display: none;
  }
}
</style>
