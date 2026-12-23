<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import { channelStates } from '../search-display';
import { useSearchPageContext } from '../use-search-page';

/** 页面顶部：自动搜索现在能不能用、今天用了多少次、下一次搜什么 */
const { page, searchChannel, nextAuto } = useSearchPageContext();

const state = computed(
  () => channelStates[searchChannel.value?.state ?? ''] ?? { label: '未就绪', tone: 'waiting' as const }
);
/** 只能手动去查的渠道，给出网址 */
const linkChannels = computed(() =>
  (page.value?.channels ?? []).filter(item => !item.automated && item.is_enabled && item.url)
);
</script>

<template>
  <div class="min-h-56px flex flex-wrap items-center gap-x-32px gap-y-8px px-20px py-12px">
    <h2 class="text-16px font-600">全球猎手</h2>
    <template v-if="page">
      <span class="flex-y-center gap-8px">
        <span class="text-secondary">自动搜索</span>
        <StatusTag v-bind="state" />
        <span v-if="searchChannel?.state_reason" class="text-secondary">{{ searchChannel.state_reason }}</span>
      </span>
      <span v-if="searchChannel">
        <span class="mr-8px text-secondary">今天</span>
        <strong class="font-600">{{ searchChannel.usage.today }}</strong>
        / {{ searchChannel.daily_limit || '不限' }} 次
      </span>
      <span>
        <span class="mr-8px text-secondary">下一次</span>
        {{ page.settings.auto_enabled ? nextAuto : '未开启' }}
      </span>
      <nav v-if="linkChannels.length" class="ml-auto flex flex-wrap gap-16px" aria-label="手动查询的网站">
        <a
          v-for="channel in linkChannels"
          :key="channel.id"
          class="text-primary hover:underline"
          :href="channel.url"
          target="_blank"
          rel="noopener noreferrer"
        >
          {{ channel.name }} ↗
        </a>
      </nav>
    </template>
  </div>
</template>
