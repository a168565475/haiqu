<script setup lang="ts">
import { watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useFloatingBox } from '@/hooks/use-floating-box';
import type { ResizeEdge } from '@/hooks/use-floating-box';
import { localStg } from '@/utils/storage';
import { layers } from '@/theme/layers';
import { guideRequested } from '@/components/guide/guide-request';
import { guideStarts } from '@/components/guide/guide-running';
import AssistantMascot from './assistant-mascot.vue';
import AssistantPanel from './assistant-panel.vue';

/** 浮在页面上的聊天窗：不占页面宽度，换页面、点别处、开弹窗都不受影响；收起后变成小助手 */
const assistant = useAssistantStore();
const messages = useAssistantMessagesStore();
const route = useRoute();
const edges: ResizeEdge[] = ['n', 'e', 's', 'w', 'ne', 'nw', 'se', 'sw'];

const { style, drag, resize } = useFloatingBox({
  saved: localStg.get('assistantWindow'),
  initial: { right: 24, bottom: 72, width: 400, height: 600 },
  min: { width: 360, height: 320 },
  save: box => localStg.set('assistantWindow', box)
});

function grab(event: PointerEvent) {
  if (!(event.target as Element).closest('button')) drag(event);
}

/** 从企业微信的通知卡片点进来，网址里带着是哪一条。这几个页面以前由铃铛接 */
const linkedPages = [
  '/',
  '/workbench/production-overview',
  '/workbench/workshop',
  '/workbench/purchase',
  '/workbench/sewing-outsourcing',
  '/workbench/merchandiser',
  '/workbench/warehouse'
];
watch(
  () => (assistant.hasMessages && linkedPages.includes(route.path) ? route.query.notification : undefined),
  id => {
    if (typeof id !== 'string') return;
    messages.open(id).catch(() => ElMessage.warning('这条通知打不开了，可以在“消息”里找。'));
  },
  { immediate: true }
);

// 引导开始时让开：要填的地方可能就在它下面。中途自己再打开的，不再收
watch([guideRequested, guideStarts], ([request, starts], [, before]) => {
  if (request || starts !== before) assistant.opened = false;
});
</script>

<template>
  <!-- 里面的下拉要在聊天窗上面 -->
  <ElConfigProvider :z-index="layers.chat + 1">
    <section v-show="assistant.opened" class="assistant-window" :style="style" data-testid="assistant-window">
      <AssistantPanel @grab="grab" />
      <span
        v-for="edge in edges"
        :key="edge"
        class="resize-edge"
        :class="`is-${edge}`"
        :data-edge="edge"
        @pointerdown="resize($event, edge)"
      />
    </section>
  </ElConfigProvider>
  <AssistantMascot v-if="!assistant.opened" />
</template>

<style scoped lang="scss">
/* 一直在最上面：高过页面自己的弹窗，低过引导的提示和确认框 */
.assistant-window {
  position: fixed;
  z-index: var(--erp-layer-chat);
  overflow: hidden;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: 12px;
  background: var(--erp-color-surface);
  box-shadow: 0 18px 48px color-mix(in srgb, var(--erp-shadow-color) 22%, transparent);
}

.resize-edge {
  position: absolute;
  touch-action: none;

  &.is-n,
  &.is-s {
    right: 12px;
    left: 12px;
    height: 6px;
    cursor: ns-resize;
  }

  &.is-e,
  &.is-w {
    top: 12px;
    bottom: 12px;
    width: 6px;
    cursor: ew-resize;
  }

  &.is-ne,
  &.is-nw,
  &.is-se,
  &.is-sw {
    width: 14px;
    height: 14px;
  }

  &.is-ne,
  &.is-sw {
    cursor: nesw-resize;
  }

  &.is-nw,
  &.is-se {
    cursor: nwse-resize;
  }

  &.is-n,
  &.is-ne,
  &.is-nw {
    top: 0;
  }

  &.is-s,
  &.is-se,
  &.is-sw {
    bottom: 0;
  }

  &.is-e,
  &.is-ne,
  &.is-se {
    right: 0;
  }

  &.is-w,
  &.is-nw,
  &.is-sw {
    left: 0;
  }
}

@media print {
  .assistant-window {
    display: none;
  }
}
</style>
