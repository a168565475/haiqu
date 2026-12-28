<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { ArrowDown, ArrowRight } from '@element-plus/icons-vue';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { AssistantMessage } from '@/types/assistant';
import { groupMessages, shortTime } from '../message-lines';
import type { MessageGroup } from '../message-lines';

/** 标题在左，谁交代的在右；同一天同一种的 ERP 通知叠成一行，点开再看 */
const messages = useAssistantMessagesStore();
const auth = useAuthStore();
const router = useRouter();
const groups = computed(() => groupMessages(messages.items));
const unfolded = ref<Set<string>>(new Set());
const opening = ref('');

const isNew = (group: MessageGroup) => group.rows.some(row => !row.read_at);
const folded = (group: MessageGroup) => group.rows.length > 1 && !unfolded.value.has(group.rows.at(-1)!.id);

function toggle(group: MessageGroup) {
  // 用最早的那条记：上面来了新的，展开的还是展开的
  const { id } = group.rows.at(-1)!;
  if (!unfolded.value.delete(id)) unfolded.value.add(id);
}

async function open(row: AssistantMessage) {
  if (opening.value) return;
  opening.value = row.id;
  try {
    await messages.open(row.id);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '这条消息打不开，请再试一次。' }));
  } finally {
    opening.value = '';
  }
}

async function readAll() {
  try {
    await messages.readAll();
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有标记成功，请再试一次。' }));
  }
}
</script>

<template>
  <div class="min-h-0 flex-1 overflow-auto" :aria-busy="messages.loading">
    <div v-if="messages.unread || auth.user?.factory_work_enabled" class="toolbar">
      <span class="text-secondary">{{ messages.unread ? `${messages.unread} 条没看` : '都看过了' }}</span>
      <ElButton v-if="messages.unread" link type="primary" @click="readAll">全部标为已读</ElButton>
      <span class="flex-1" />
      <ElButton
        v-if="auth.user?.factory_work_enabled"
        link
        type="primary"
        @click="router.push({ name: 'factory-work' })"
      >
        我的工作
      </ElButton>
    </div>

    <ul v-if="groups.length">
      <li v-for="group in groups" :key="group.key" class="group">
        <button
          v-if="group.rows.length > 1"
          type="button"
          class="row"
          :class="{ 'is-new': isNew(group) }"
          :aria-expanded="!folded(group)"
          @click="toggle(group)"
        >
          <span class="row-title">
            <span class="min-w-0 ellipsis-text">{{ group.rows[0]!.event_name }}</span>
            <span class="flex-none text-secondary">{{ group.rows.length }} 条</span>
          </span>
          <span class="row-side">
            ERP 通知
            <ElIcon>
              <ArrowRight v-if="folded(group)" />
              <ArrowDown v-else />
            </ElIcon>
          </span>
          <span class="row-body">{{ group.rows[0]!.title }}</span>
          <time class="row-time" :datetime="group.rows[0]!.created_at">
            {{ shortTime(group.rows[0]!.created_at) }}
          </time>
        </button>
        <template v-if="!folded(group)">
          <button
            v-for="row in group.rows"
            :key="row.id"
            type="button"
            class="row"
            :class="{ 'is-new': !row.read_at, 'is-inner': group.rows.length > 1, 'is-mine': row.source !== 'ERP' }"
            :disabled="opening === row.id"
            @click="open(row)"
          >
            <span class="row-title">
              <span class="min-w-0 ellipsis-text" :title="row.title">{{ row.title }}</span>
            </span>
            <span class="row-side">{{ group.rows.length > 1 ? '' : row.source_label }}</span>
            <span class="row-body">{{ row.body }}</span>
            <time class="row-time" :datetime="row.created_at">{{ shortTime(row.created_at) }}</time>
          </button>
        </template>
      </li>
    </ul>
    <div v-if="messages.errorText" class="flex-col items-center gap-8px py-32px">
      <p class="text-danger" role="alert">{{ messages.errorText }}</p>
      <ElButton @click="messages.load()">重试</ElButton>
    </div>
    <p v-else-if="!groups.length" class="py-32px text-center text-secondary">
      {{ messages.loading ? '正在加载…' : '还没有消息' }}
    </p>
    <div v-else-if="messages.hasMore" class="py-8px text-center">
      <ElButton text :loading="messages.loading" @click="messages.loadMore()">看更早的</ElButton>
    </div>
  </div>
</template>

<style scoped lang="scss">
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--erp-color-border);
  font-size: 13px;
}

.group {
  border-bottom: 1px solid var(--erp-color-border);
}

/* 两列：左边标题、内容，右边是谁交代的、时间 */
.row {
  position: relative;
  display: grid;
  width: 100%;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 2px 12px;
  padding: 10px 16px 10px 24px;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
    outline-offset: -2px;
  }

  /* 没看过的：左边一个点，标题加粗 */
  &.is-new::before {
    position: absolute;
    top: 17px;
    left: 10px;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--erp-color-danger);
    content: '';
  }

  &.is-new .row-title {
    font-weight: 600;
  }

  &.is-mine .row-side {
    color: var(--erp-color-brand);
  }

  &.is-inner {
    padding-left: 36px;

    &::before {
      left: 22px;
    }
  }
}

.row-title {
  display: flex;
  min-width: 0;
  gap: 8px;
}

.row-side,
.row-time {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}

.row-body {
  overflow: hidden;
  color: var(--erp-color-text-secondary);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
