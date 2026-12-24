<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import type { AssistantDraftState } from './use-assistant-draft';

/** 填写页顶上的一条：智能体填了什么、没填什么，提醒核对 */
const props = defineProps<{ draft: AssistantDraftState }>();

const router = useRouter();
const problem = computed(() => props.draft.problem.value);
const headline = computed(() => problem.value || props.draft.headline.value);
const skipped = computed(() => props.draft.content.value?.skipped ?? []);
const notes = computed(() => props.draft.content.value?.notes ?? []);
const elsewhere = computed(() => props.draft.elsewhere.value);
</script>

<template>
  <ElAlert
    v-if="headline"
    class="flex-none"
    type="warning"
    :title="headline"
    :closable="false"
    show-icon
    data-testid="assistant-draft-notice"
  >
    <ElButton v-if="elsewhere" link type="primary" @click="router.push(elsewhere)">去那一页</ElButton>
    <ul v-if="skipped.length || notes.length" class="max-h-96px overflow-auto">
      <li v-for="item in skipped" :key="`${item.material}:${item.why}`">没填 {{ item.material }}：{{ item.why }}</li>
      <li v-for="note in notes" :key="note">{{ note }}</li>
    </ul>
  </ElAlert>
</template>
