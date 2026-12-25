<script setup lang="ts">
import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { CopyDocument } from '@element-plus/icons-vue';
import type { AssistantLetter } from '@/types/assistant';

/** 写给客户的草稿：看原文、看中文意思、复制。这里没有发送 */
const props = defineProps<{ letter: AssistantLetter }>();
const heading = computed(() => `${props.letter.kind}草稿`);

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success('已复制');
  } catch {
    ElMessage.error('没有复制成功，请选中文字自己复制。');
  }
}
</script>

<template>
  <section class="letter-card" aria-label="草稿">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">{{ heading }}</strong>
      <span class="text-13px text-secondary">{{ letter.language }}，没有发送</span>
      <div class="ml-auto">
        <ElButton v-if="letter.subject" link type="primary" :icon="CopyDocument" @click="copy(letter.subject)">
          复制标题
        </ElButton>
        <ElButton link type="primary" :icon="CopyDocument" @click="copy(letter.text)">复制正文</ElButton>
      </div>
    </header>
    <ElAlert v-if="letter.must_fix.length" type="error" :closable="false" show-icon title="这样不能发，先改这几处">
      <ul class="pl-16px">
        <li v-for="item in letter.must_fix" :key="item">{{ item }}</li>
      </ul>
    </ElAlert>
    <ElAlert v-if="letter.look_at.length" type="warning" :closable="false" show-icon title="发之前核对">
      <ul class="pl-16px">
        <li v-for="item in letter.look_at" :key="item">{{ item }}</li>
      </ul>
    </ElAlert>
    <p v-if="letter.subject" class="[overflow-wrap:anywhere] font-600">{{ letter.subject }}</p>
    <p class="[overflow-wrap:anywhere] whitespace-pre-wrap">{{ letter.text }}</p>
    <details v-if="letter.meaning">
      <summary class="cursor-pointer text-13px text-secondary">中文意思</summary>
      <p class="[overflow-wrap:anywhere] mt-6px whitespace-pre-wrap text-13px">{{ letter.meaning }}</p>
    </details>
  </section>
</template>

<style scoped lang="scss">
.letter-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
