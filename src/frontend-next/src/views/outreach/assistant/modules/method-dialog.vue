<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { AssistantMethodDetail } from '@/types/outreach';
import MarkdownText from '@/components/common/markdown-text.vue';

const props = defineProps<{ detail: AssistantMethodDetail | null; loading: boolean }>();
const visible = defineModel<boolean>({ required: true });
const title = computed(() => (props.detail ? `${props.detail.id} ${props.detail.title}` : '方法'));
</script>

<template>
  <AppWindowDialog v-model="visible" :title="title" :width="860">
    <div v-loading="loading" class="min-h-200px">
      <template v-if="detail">
        <p class="mb-8px text-secondary">{{ detail.group_name }}</p>
        <MarkdownText :source="detail.content" />
      </template>
    </div>
  </AppWindowDialog>
</template>
