<script setup lang="ts">
import { ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { getNotificationInbox, notificationInboxError } from '@/api/notifications';
import PagePanel from '@/components/page/page-panel.vue';
import { useNotificationsStore } from '@/stores/notifications';
import type { NotificationItem } from '@/types/notifications';
import SectionState from './section-state.vue';

/** 未读消息：默认显示最近两条，展开后分页 */
const PAGE_SIZE = 10;
const notifications = useNotificationsStore();
const router = useRouter();
const messages = ref<NotificationItem[]>([]);
const count = ref<number | null>(null);
const page = ref(1);
const expanded = ref(false);
const revision = ref(0);
const loading = ref(false);
const error = ref('');

watch(
  [page, revision],
  async ([number], _previous, onCleanup) => {
    const request = new AbortController();
    onCleanup(() => request.abort());
    error.value = '';
    loading.value = true;
    try {
      const result = await getNotificationInbox(number, request.signal, true);
      if (request.signal.aborted) return;
      if (number > 1 && !result.data.length) {
        page.value = 1;
        return;
      }
      messages.value = result.data;
      count.value = result.count;
    } catch (cause) {
      if (request.signal.aborted) return;
      error.value = notificationInboxError(cause, '未读消息加载失败。');
      messages.value = [];
      count.value = null;
    } finally {
      if (!request.signal.aborted) loading.value = false;
    }
  },
  { immediate: true }
);

function refresh() {
  revision.value += 1;
}

watch(
  () => notifications.unread,
  (unread, previous) => {
    if (unread !== null && previous !== null) refresh();
  }
);

function toggle() {
  expanded.value = !expanded.value;
  page.value = 1;
}

/** 交给页头的消息窗口打开：那里显示正文，并重新核实业务单据权限 */
async function open(item: NotificationItem) {
  const { query } = router.currentRoute.value;
  if (query.notification === item.id) await router.replace({ query: { ...query, notification: undefined } });
  await router.replace({ query: { ...query, notification: item.id } });
}

const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Shanghai'
});
</script>

<template>
  <PagePanel title="未读消息" :note="count === null ? '—' : `${count} 条`" flush>
    <SectionState v-if="error" :error="error" @retry="refresh" />
    <SectionState v-else-if="!messages.length" :loading="loading" :text="loading ? '' : '暂无未读消息'" />
    <template v-else>
      <button
        v-for="item in expanded ? messages : messages.slice(0, 2)"
        :key="item.id"
        type="button"
        class="msgrow"
        @click="open(item)"
      >
        <span class="min-w-0 break-words">{{ item.title }}</span>
        <time class="ml-auto shrink-0 text-12px text-secondary" :datetime="item.created_at">
          {{ timeFormat.format(new Date(item.created_at)) }}
        </time>
      </button>
      <div v-if="(count ?? 0) > 2" class="flex flex-wrap items-center gap-8px px-16px py-6px">
        <ElButton link type="primary" :aria-expanded="expanded" @click="toggle">
          {{ expanded ? '收起' : '查看全部未读' }}
        </ElButton>
        <ElPagination
          v-if="expanded && (count ?? 0) > PAGE_SIZE"
          v-model:current-page="page"
          size="small"
          :total="count ?? 0"
          :page-size="PAGE_SIZE"
          :pager-count="5"
          layout="prev, pager, next"
        />
      </div>
    </template>
  </PagePanel>
</template>

<style scoped lang="scss">
.msgrow {
  display: flex;
  width: 100%;
  align-items: baseline;
  gap: 8px;
  padding: 9px 16px;
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }
}
</style>
