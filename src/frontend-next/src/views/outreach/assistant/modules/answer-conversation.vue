<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { Document } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import { isBusy } from '../assistant-display';
import type { AssistantState } from '../use-assistant';
import AnswerResult from './answer-result.vue';
import AnswerWaiting from './answer-waiting.vue';
import QuestionForm from './question-form.vue';

const props = defineProps<{ assistant: AssistantState }>();
const emit = defineEmits<{ method: [id: string] }>();
const { canAsk, active, activeScenario, answerList, busy, follow, submitFollowUp, retry } = props.assistant;

const messageList = ref<HTMLElement>();
onMounted(() => {
  answerList.value = messageList.value ?? null;
});
</script>

<template>
  <main
    v-if="active"
    class="min-h-0 min-w-0 flex-col overflow-hidden border-1 border-line rounded-8px border-solid bg-surface"
  >
    <header class="shrink-0 border-b-1 border-line border-solid px-20px py-10px">
      <h2 class="ellipsis-text text-16px font-600" :title="active.title">{{ active.title }}</h2>
      <p class="flex flex-wrap gap-x-16px text-secondary">
        <span>{{ activeScenario?.title || active.scenario }}</span>
        <RouterLink
          v-if="active.company_id"
          class="text-primary hover:underline"
          :to="{ name: 'outreach-companies', query: { open: active.company_id } }"
        >
          {{ active.company_name }}
        </RouterLink>
        <span>{{ formatDateTime(active.created_at) }}</span>
      </p>
    </header>

    <div ref="messageList" class="min-h-0 flex-1 overflow-auto px-20px py-16px">
      <div class="max-w-920px flex-col gap-20px">
        <article v-for="message in active.messages" :key="message.id" class="flex-col gap-12px">
          <div class="question">
            <p v-if="message.question" class="whitespace-pre-wrap">{{ message.question }}</p>
            <p v-if="message.files?.length" class="flex flex-wrap gap-x-12px">
              <span v-for="file in message.files" :key="file.id" class="inline-flex items-center gap-4px">
                <ElIcon><Document /></ElIcon>
                {{ file.filename }}
              </span>
            </p>
            <details v-if="message.attachment">
              <summary class="cursor-pointer text-secondary">资料 {{ message.attachment.length }} 字</summary>
              <pre class="[font-family:inherit] max-h-220px overflow-auto whitespace-pre-wrap">{{
                message.attachment
              }}</pre>
            </details>
            <p v-if="message.use_web" class="text-12px text-secondary">联网查</p>
          </div>

          <AnswerWaiting v-if="isBusy(message.status)" :message="message" />
          <div v-else-if="message.status === 'FAILED'" class="flex-col items-start gap-8px">
            <ElAlert :title="message.error || '没有答完'" type="error" show-icon :closable="false" />
            <ElButton v-if="canAsk" size="small" @click="retry(message)">重新提问</ElButton>
          </div>
          <AnswerResult v-else :message="message" :thread-id="active.id" @method="emit('method', $event)" />
        </article>
      </div>
    </div>

    <section
      v-if="canAsk"
      class="shrink-0 border-t-1 border-line border-solid px-20px py-12px"
      aria-label="继续问"
      @paste="follow.onPaste"
    >
      <QuestionForm
        :state="follow"
        :can-web="Boolean(activeScenario?.web)"
        :placeholder="busy ? '答完后可以继续问' : '继续问'"
        submit-text="发送"
        :rows="{ paste: 4, min: 2, max: 6 }"
        :disabled="busy"
        @submit="submitFollowUp"
      />
    </section>
  </main>
</template>

<style scoped lang="scss">
.question {
  align-self: flex-end;
  max-width: 86%;
  padding: 8px 14px;
  border-radius: 8px;
  background: var(--erp-color-selected);
}
</style>
