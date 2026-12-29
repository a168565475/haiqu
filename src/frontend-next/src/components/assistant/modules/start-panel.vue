<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { Right } from '@element-plus/icons-vue';
import { getNotificationTarget, notificationInboxError } from '@/api/notifications';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantTodosStore } from '@/store/modules/assistant-todos';
import { notificationRoute } from '@/utils/notificationTarget';
import { useAuthStore } from '@/stores/auth';
import { greeting } from '../message-lines';
import { usePageOpener } from '../use-page-opener';
import ChipList from './chip-list.vue';
import MessageQuote from './message-quote.vue';
import TodoCard from './todo-card.vue';

/** 还没开始问的时候：打个招呼，列出等着办的，给几个常用的；从消息点进来的，先放那条消息 */
const assistant = useAssistantStore();
const todos = useAssistantTodosStore();
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const openPage = usePageOpener();
const going = ref(false);

const hello = computed(() => {
  const when = greeting();
  const name = auth.user?.employee?.display_name || auth.user?.display_name;
  return name ? `${name}，${when}` : when;
});

/** ERP 通知的去处点的时候再问一次：单子可能删了，权限可能收了 */
async function goToSource() {
  const { about } = assistant;
  if (!about || going.value) return;
  going.value = true;
  try {
    await router.push(notificationRoute(about.event_code, await getNotificationTarget(about.id)));
  } catch (error) {
    ElMessage.warning(notificationInboxError(error, '这张单现在打不开。'));
  } finally {
    going.value = false;
  }
}

const doing = computed(() => (assistant.shortcuts?.do ?? []).map(({ title, guide }) => ({ key: guide.key, title })));
const asking = computed(() => (assistant.shortcuts?.ask ?? []).map(title => ({ key: title, title })));

function start(key: string) {
  const item = assistant.shortcuts?.do.find(({ guide }) => guide.key === key);
  if (item) openPage(item.path, item.guide);
}

onMounted(() => {
  assistant.loadShortcuts();
});
watch(
  () => assistant.opened,
  opened => opened && todos.loadIfStale()
);
// 这里已经列出来了，收起后小助手不用再说一遍
watch(
  () => assistant.opened && !assistant.about && todos.whole && todos.count > 0,
  shown => shown && todos.markTold(),
  { immediate: true }
);
</script>

<template>
  <div v-if="assistant.about" class="flex-col gap-12px">
    <MessageQuote
      :title="assistant.about.title"
      :body="assistant.about.body"
      :source="assistant.about.source_label"
      :at="assistant.about.created_at"
    >
      <ElButton
        v-if="assistant.about.link"
        link
        type="primary"
        class="ml-auto"
        :title="assistant.about.link.title"
        @click="openPage(assistant.about.link.path)"
      >
        {{ assistant.about.link.label }}
        <ElIcon><Right /></ElIcon>
      </ElButton>
      <ElButton
        v-else-if="assistant.about.source === 'ERP' && assistant.about.target_accessible"
        link
        type="primary"
        class="ml-auto"
        :loading="going"
        @click="goToSource"
      >
        去看看
        <ElIcon><Right /></ElIcon>
      </ElButton>
    </MessageQuote>
    <p class="text-13px text-secondary">要接着问这件事，直接在下面写。</p>
  </div>
  <div v-else-if="assistant.usable" class="flex-col gap-20px">
    <p class="text-18px font-600">{{ hello }}</p>
    <section v-if="todos.groups.length" aria-label="等着办的">
      <h3 class="mb-8px text-13px text-secondary">等着办的</h3>
      <TodoCard :groups="todos.groups" />
    </section>
    <section v-if="assistant.shortcuts?.do.length" aria-label="带你办">
      <h3 class="mb-8px text-13px text-secondary">带你办</h3>
      <ChipList :items="doing" @pick="start" />
    </section>
    <section v-if="assistant.shortcuts?.ask.length" aria-label="直接问">
      <h3 class="mb-8px text-13px text-secondary">直接问</h3>
      <ChipList :items="asking" :disabled="assistant.sending" @pick="assistant.send($event, route.path)" />
    </section>
  </div>
</template>
