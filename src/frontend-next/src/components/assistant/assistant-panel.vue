<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ArrowLeft, Clock, Close, EditPen, Memo, Setting } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { guideRequested } from '@/components/guide/guide-request';
import AskBox from './modules/ask-box.vue';
import ConversationList from './modules/conversation-list.vue';
import TurnItem from './modules/turn-item.vue';
import { usePageOpener } from './use-page-opener';

const assistant = useAssistantStore();
const route = useRoute();
const router = useRouter();
const openPage = usePageOpener();
const list = ref<HTMLElement>();
const askBox = ref<InstanceType<typeof AskBox>>();
let followBottom = true;

/** 正在往上翻看时，不要被新文字拉回底部 */
function onScroll() {
  const el = list.value;
  if (el) followBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
}

async function scrollToBottom() {
  await nextTick();
  if (list.value && followBottom) list.value.scrollTop = list.value.scrollHeight;
}

watch(() => assistant.turns, scrollToBottom, { deep: true });
watch(
  () => [assistant.turns.length, assistant.conversationId, assistant.view],
  () => {
    followBottom = true;
    scrollToBottom();
  }
);

// 屏幕窄时对话栏盖住整页，打开了别的页面、或在这一页开始引导时就让开
watch([() => route.fullPath, guideRequested], () => {
  if (window.matchMedia?.('(max-width: 1200px)').matches) assistant.opened = false;
});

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
    <header class="panel-header">
      <ElButton
        v-if="assistant.view === 'history'"
        text
        :icon="ArrowLeft"
        aria-label="返回对话"
        title="返回对话"
        @click="assistant.view = 'chat'"
      />
      <h2 class="min-w-0 flex-1 ellipsis-text text-16px font-600">
        {{ assistant.view === 'history' ? '历史对话' : assistant.title || '企业智能体' }}
      </h2>
      <ElTag v-if="assistant.status?.testing" type="warning">测试身份</ElTag>
      <ElButton
        v-if="assistant.view === 'chat'"
        text
        :icon="Clock"
        aria-label="历史对话"
        title="历史对话"
        @click="assistant.showHistory()"
      />
      <ElButton text :icon="EditPen" aria-label="新对话" title="新对话" @click="assistant.newConversation()" />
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
      <ElButton text :icon="Close" aria-label="关闭" title="关闭" @click="assistant.opened = false" />
    </header>

    <ConversationList v-if="assistant.view === 'history'" />
    <template v-else>
      <div ref="list" class="min-h-0 flex-1 overflow-auto px-16px py-16px" @scroll.passive="onScroll">
        <div class="flex-col gap-24px">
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
  width: 420px;
  height: 100%;
  flex: none;
  flex-direction: column;
  border-left: 1px solid var(--erp-color-border);
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  font-size: 14px;
}

.panel-header {
  display: flex;
  height: 48px;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 0 8px 0 16px;
  border-bottom: 1px solid var(--erp-color-border);

  :deep(.el-button) {
    width: 32px;
    margin: 0;
    padding: 0;
  }
}

/* 屏幕窄时盖住整页，不再和业务页面抢宽度 */
@media (max-width: 1200px) {
  .assistant-panel {
    position: fixed;
    z-index: 1500;
    inset: 0;
    width: auto;
    border-left: 0;
  }
}
</style>
