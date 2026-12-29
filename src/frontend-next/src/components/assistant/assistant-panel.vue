<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { useResizeObserver } from '@vueuse/core';
import { ArrowLeft, Clock, EditPen, Memo, Minus, Setting } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import AskBox from './modules/ask-box.vue';
import ConversationList from './modules/conversation-list.vue';
import MessageList from './modules/message-list.vue';
import StartPanel from './modules/start-panel.vue';
import TurnItem from './modules/turn-item.vue';
import MascotFace from './mascot-face.vue';
import { useSleep } from './mood';
import type { Mood } from './mood';
import { usePageOpener } from './use-page-opener';

/** 按住标题栏拖动，由外面的聊天窗处理 */
const emit = defineEmits<{ grab: [event: PointerEvent] }>();
const assistant = useAssistantStore();
const messages = useAssistantMessagesStore();
const router = useRouter();
const openPage = usePageOpener();
const list = ref<HTMLElement>();
const content = ref<HTMLElement>();
const askBox = ref<InstanceType<typeof AskBox>>();
let followBottom = true;

const rest = useSleep();
/** 他打字时在听，答的时候嘴在动 */
const mood = computed<Mood>(() => {
  if (!assistant.usable) return 'offline';
  const { activeTurn } = assistant;
  if (activeTurn) return activeTurn.answer ? 'speaking' : 'thinking';
  return assistant.draft ? 'listening' : rest.value;
});

/** 正在往上翻看时，不要被新文字拉回底部 */
function onScroll() {
  const el = list.value;
  if (el) followBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
}

async function scrollToBottom() {
  await nextTick();
  // 首页从头看，有了问答才跟到最下面
  if (list.value && followBottom && assistant.turns.length) list.value.scrollTop = list.value.scrollHeight;
}

// 回答是匀着写出来的，高度一直在变：高度变了就跟着滚
useResizeObserver(content, scrollToBottom);
watch(() => assistant.turns, scrollToBottom, { deep: true });
watch(
  () => [assistant.turns.length, assistant.conversationId, assistant.view],
  async () => {
    // 打开只有一问、已经答完的对话（例如每日简报），从头看起
    const [only, ...others] = assistant.turns;
    followBottom = !only || others.length > 0 || only.active;
    await scrollToBottom();
    if (!followBottom && list.value) list.value.scrollTop = 0;
  }
);

function onDrop(event: DragEvent) {
  askBox.value?.add([...(event.dataTransfer?.files ?? [])]);
}

onMounted(() => {
  assistant.setPageOpener(openPage);
  scrollToBottom();
});
onBeforeUnmount(() => assistant.setPageOpener(() => {}));
</script>

<template>
  <aside id="assistant-panel" class="assistant-panel" aria-label="企业智能体" @dragover.prevent @drop.prevent="onDrop">
    <header class="panel-header" @pointerdown="emit('grab', $event)">
      <ElButton
        v-if="assistant.view === 'history'"
        text
        :icon="ArrowLeft"
        aria-label="返回对话"
        title="返回对话"
        @click="assistant.view = 'chat'"
      />
      <MascotFace v-else :mood="mood" class="h-36px w-36px flex-none" />
      <h2 v-if="assistant.view === 'history'" class="min-w-0 flex-1 ellipsis-text text-16px font-600">历史对话</h2>
      <div v-else-if="assistant.hasMessages" class="tabs" role="tablist" aria-label="对话和消息">
        <button type="button" role="tab" :aria-selected="assistant.view === 'chat'" @click="assistant.view = 'chat'">
          对话
        </button>
        <button type="button" role="tab" :aria-selected="assistant.view === 'messages'" @click="messages.show()">
          消息
          <span v-if="messages.unread" class="count" :aria-label="`${messages.unread} 条没看`">
            {{ messages.unread > 99 ? '99+' : messages.unread }}
          </span>
        </button>
      </div>
      <span class="flex-1" />
      <ElTag v-if="assistant.status?.testing" type="warning">测试身份</ElTag>
      <template v-if="assistant.view !== 'messages'">
        <ElButton
          v-if="assistant.view === 'chat'"
          text
          :icon="Clock"
          aria-label="历史对话"
          title="历史对话"
          @click="assistant.showHistory()"
        />
        <ElButton text :icon="EditPen" aria-label="新对话" title="新对话" @click="assistant.newConversation()" />
      </template>
      <ElButton
        v-if="assistant.status?.remembers || assistant.status?.reads_files"
        text
        :icon="Memo"
        aria-label="我的智能体"
        title="我的智能体：记住的内容和文件"
        @click="router.push({ name: 'assistant-mine' })"
      />
      <ElButton
        v-if="assistant.status?.can_manage"
        text
        :icon="Setting"
        aria-label="管理智能体"
        title="管理智能体"
        @click="router.push({ name: 'settings-assistant' })"
      />
      <ElButton text :icon="Minus" aria-label="收起" title="收起" @click="assistant.opened = false" />
    </header>

    <MessageList v-if="assistant.view === 'messages'" />
    <ConversationList v-else-if="assistant.view === 'history'" />
    <template v-else>
      <div ref="list" class="min-h-0 flex-1 overflow-auto px-16px py-16px" @scroll.passive="onScroll">
        <div ref="content" class="flex-col gap-24px">
          <StartPanel v-if="!assistant.turns.length && !assistant.conversationId && !assistant.loading" />
          <TurnItem v-for="turn in assistant.turns" :key="turn.id" :turn="turn" />
          <p v-if="assistant.loading" class="text-center text-secondary">正在加载…</p>
          <p v-if="assistant.errorText" class="text-danger" role="alert">{{ assistant.errorText }}</p>
          <p v-else-if="!assistant.usable && assistant.status" class="text-secondary">{{ assistant.status.reason }}</p>
        </div>
      </div>
      <AskBox ref="askBox" />
    </template>
  </aside>
</template>

<style scoped lang="scss">
.assistant-panel {
  display: flex;
  height: 100%;
  flex-direction: column;
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  font-size: 14px;
}

.tabs {
  display: flex;
  height: 100%;
  flex: none;
  margin-left: 4px;

  button {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 2px 8px 0;
    border-bottom: 2px solid transparent;
    color: var(--erp-color-text-secondary);
    font-size: 15px;

    &[aria-selected='true'] {
      border-color: var(--erp-color-brand);
      color: var(--erp-color-text-primary);
      font-weight: 600;
    }

    &:hover {
      color: var(--erp-color-text-primary);
    }

    &:focus-visible {
      outline: 2px solid var(--erp-color-focus);
      outline-offset: -2px;
    }
  }
}

.count {
  min-width: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--erp-color-danger);
  color: var(--erp-color-text-inverse);
  font-size: 11px;
  font-weight: 400;
  line-height: 18px;
  text-align: center;
}

.panel-header {
  display: flex;
  height: 48px;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 0 8px 0 12px;
  border-bottom: 1px solid var(--erp-color-border);
  cursor: move;
  touch-action: none;
  user-select: none;

  :deep(.el-button) {
    width: 32px;
    margin: 0;
    padding: 0;
  }
}
</style>
