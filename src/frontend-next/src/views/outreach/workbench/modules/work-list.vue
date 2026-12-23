<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import { useAuthStore } from '@/stores/auth';
import type { WorkbenchSummary } from '@/types/outreach';
import type { TaskKey, WorkTask } from '../workbench-display';
import LeadRows from './lead-rows.vue';
import ReplyRows from './reply-rows.vue';
import ReviewRows from './review-rows.vue';

/** 三类待办共用一块位置，按页签切换 */
const props = defineProps<{ data: WorkbenchSummary; tasks: WorkTask[]; tab: TaskKey }>();
const emit = defineEmits<{ choose: [tab: TaskKey] }>();

const router = useRouter();
const auth = useAuthStore();

const current = computed(() => props.tasks.find(item => item.key === props.tab));
const isEmpty = computed(() => !props.data[props.tab].items.length);
const emptyText: Record<TaskKey, string> = {
  replies: '没有待处理的回信',
  review: '没有待审核的开发信',
  leads: '没有待开发的 A/B 客户'
};
</script>

<template>
  <PagePanel title="待处理" flush>
    <template #actions>
      <ElRadioGroup :model-value="tab" aria-label="待处理的内容" @change="emit('choose', $event as TaskKey)">
        <ElRadioButton v-for="item in tasks" :key="item.key" :value="item.key">
          {{ item.tabLabel }}{{ item.count ? ` ${item.count}` : '' }}
        </ElRadioButton>
      </ElRadioGroup>
      <ElButton v-if="current" @click="router.push(current.route)">查看全部</ElButton>
    </template>

    <div v-if="isEmpty" class="flex-col-center gap-12px py-56px text-secondary">
      {{ emptyText[tab] }}
      <ElButton
        v-if="tab === 'leads' && auth.hasPermission('outreach.view_searchsettings')"
        type="primary"
        plain
        @click="router.push({ name: 'outreach-search' })"
      >
        去找客户
      </ElButton>
    </div>
    <ReplyRows v-else-if="tab === 'replies'" :items="data.replies.items" />
    <ReviewRows v-else-if="tab === 'review'" :items="data.review.items" />
    <LeadRows v-else :items="data.leads.items" />
  </PagePanel>
</template>
