<script setup lang="ts">
import { useRoute } from 'vue-router';
import { useAssistantStore } from '@/store/modules/assistant';

const assistant = useAssistantStore();
const route = useRoute();

async function submit() {
  const question = assistant.draft;
  if (!question.trim() || assistant.activeTurn) return;
  assistant.draft = '';
  // 没发出去就把字还回来；这时如果又打了新的字，不覆盖
  if (!(await assistant.send(question, route.path))) assistant.draft ||= question;
}

function onEnter(event: KeyboardEvent | Event) {
  const key = event as KeyboardEvent;
  // 输入法选字时的回车不发送
  if (key.shiftKey || key.isComposing || key.keyCode === 229) return;
  key.preventDefault();
  submit();
}
</script>

<template>
  <form class="ask-box" @submit.prevent="submit">
    <ElInput
      v-model="assistant.draft"
      type="textarea"
      resize="none"
      maxlength="2000"
      :autosize="{ minRows: 2, maxRows: 8 }"
      :disabled="!assistant.usable"
      :placeholder="assistant.usable ? '想查什么，直接问' : assistant.status?.reason"
      aria-label="问题"
      @keydown.enter="onEnter"
    />
    <div class="mt-8px flex justify-end">
      <ElButton v-if="assistant.activeTurn" @click="assistant.stop()">停止</ElButton>
      <ElButton
        v-else
        type="primary"
        native-type="submit"
        :loading="assistant.sending"
        :disabled="!assistant.usable || !assistant.draft.trim()"
      >
        发送
      </ElButton>
    </div>
  </form>
</template>

<style scoped lang="scss">
.ask-box {
  flex: none;
  padding: 12px 16px;
  border-top: 1px solid var(--erp-color-border);
}
</style>
