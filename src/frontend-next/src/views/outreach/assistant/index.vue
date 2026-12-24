<script setup lang="ts">
import MarkdownText from '@/components/common/markdown-text.vue';
import AnswerConversation from './modules/answer-conversation.vue';
import AskComposer from './modules/ask-composer.vue';
import MethodDialog from './modules/method-dialog.vue';
import MethodList from './modules/method-list.vue';
import ThreadList from './modules/thread-list.vue';
import { useAssistant } from './use-assistant';
import { useMethodLibrary } from './use-method-library';

const assistant = useAssistant();
const {
  canView,
  canAsk,
  tab,
  meta,
  threads,
  active,
  loading,
  errorMessage,
  scenarioMap,
  load,
  selectThread,
  newThread
} = assistant;
const {
  methodGroup,
  methodQuery,
  methods,
  websites,
  libraryLoading,
  libraryError,
  methodDetail,
  methodOpen,
  methodLoading,
  filteredMethods,
  loadLibrary,
  openMethod
} = useMethodLibrary(tab);
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权使用业务助手" :image-size="72" />
  <section v-else class="h-full min-h-0 flex-col gap-12px" aria-label="业务助手">
    <header class="flex-y-center gap-16px">
      <h1 class="text-20px font-600 leading-28px">业务助手</h1>
      <ElRadioGroup v-model="tab" aria-label="业务助手的内容">
        <ElRadioButton value="ask">问助手</ElRadioButton>
        <ElRadioButton value="methods">方法库 {{ meta?.method_total }}</ElRadioButton>
        <ElRadioButton value="websites">外贸网址</ElRadioButton>
      </ElRadioGroup>
    </header>

    <ElAlert v-if="errorMessage" class="shrink-0" :title="errorMessage" type="error" show-icon :closable="false">
      <ElButton size="small" @click="load">重试</ElButton>
    </ElAlert>
    <ElAlert v-if="libraryError" class="shrink-0" :title="libraryError" type="error" show-icon :closable="false">
      <ElButton size="small" @click="loadLibrary">重试</ElButton>
    </ElAlert>

    <div v-show="tab === 'ask'" v-loading="loading" class="split">
      <ThreadList
        :threads="threads"
        :active-id="active?.id"
        :scenarios="scenarioMap"
        :can-ask="canAsk"
        @open="selectThread"
        @create="newThread"
      />
      <AnswerConversation v-if="active" :assistant="assistant" @method="openMethod" />
      <AskComposer v-else-if="meta" :assistant="assistant" />
    </div>

    <MethodList
      v-if="tab === 'methods'"
      v-model:group="methodGroup"
      v-model:query="methodQuery"
      v-loading="libraryLoading"
      class="split"
      :meta="meta"
      :methods="filteredMethods"
      :loaded="methods.length > 0"
      @open="openMethod"
    />

    <div v-if="tab === 'websites'" v-loading="libraryLoading" class="websites">
      <article
        v-for="doc in websites"
        :key="doc.title"
        class="min-w-0 border-1 border-line rounded-8px border-solid bg-surface px-20px py-16px"
      >
        <h2 class="mb-8px text-16px font-600">{{ doc.title }}</h2>
        <MarkdownText :source="doc.content" />
      </article>
    </div>

    <MethodDialog v-model="methodOpen" :detail="methodDetail" :loading="methodLoading" />
  </section>
</template>

<style scoped lang="scss">
.split {
  display: grid;
  flex: 1;
  min-height: 0;
  gap: 12px;
  grid-template-columns: 240px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
}

.websites {
  display: grid;
  flex: 1;
  min-height: 0;
  align-content: start;
  gap: 12px;
  overflow: auto;
  grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
}
</style>
