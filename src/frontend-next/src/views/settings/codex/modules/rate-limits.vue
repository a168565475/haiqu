<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import type { CodexConnectionSnapshot } from '@/types/codexConnection';
import { connectionTime, creditAvailableText, creditText } from '../connection-text';

defineProps<{ connection: CodexConnectionSnapshot }>();
</script>

<template>
  <PagePanel title="官方限额" :note="`更新时间：${connectionTime(connection.limits_updated_at)}`">
    <div class="flex-col gap-8px">
      <p v-if="!connection.rate_limits?.windows.length">使用限额：未知</p>
      <p v-for="(limit, index) in connection.rate_limits?.windows" :key="index">
        {{ limit.name || '额度窗口' }}：{{ limit.used_percent === null ? '用量未知' : `已用 ${limit.used_percent}%` }}
        <span class="block text-12px text-secondary">
          窗口 {{ limit.window_minutes === null ? '未知' : `${limit.window_minutes} 分钟` }}；重置时间
          {{ connectionTime(limit.resets_at) }}
        </span>
      </p>
      <p>额外额度：{{ creditText(connection.rate_limits) }}</p>
      <p>额外额度是否可用：{{ creditAvailableText(connection.rate_limits) }}</p>
    </div>
  </PagePanel>
</template>
