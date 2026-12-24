<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { MerchandiserFirstTask, MerchandiserOverview, MerchandiserTodo } from '@/types/merchandiserWorkbench';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone } from '../../components/plan-pages';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';

/** 今天先做的两件事：跟过了交期的任务，给最急的任务买包材 */
const props = defineProps<{ overview: MerchandiserOverview }>();
const emit = defineEmits<{ select: [key: MerchandiserTodo] }>();

const auth = useAuthStore();
const router = useRouter();
const past = computed(() => props.overview.past_tasks ?? []);
const need = computed(() => props.overview.need_tasks ?? []);
const canBuy = computed(() => canOpenPage('packaging-purchase-create', auth));

const taskPage = (task: MerchandiserFirstTask) => ({
  name: 'production-task-detail',
  params: { taskId: task.task_id }
});
const buyPage = (task: MerchandiserFirstTask) => ({
  name: 'packaging-purchase-create',
  query: { production_task_id: task.task_id }
});
const title = (task: MerchandiserFirstTask) => [task.task_number, task.products].filter(Boolean).join(' ');
const due = (task: MerchandiserFirstTask) => `交期 ${task.delivery_date.slice(5).replace('-', '/')}`;
const more = (key: 'past' | 'need', shown: number) => (props.overview.counts[key] ?? 0) > shown;
</script>

<template>
  <div class="first-tasks">
    <PagePanel title="先跟这几张" note="已过交期，早的在前" class="past-tasks" flush>
      <template v-if="more('past', past.length)" #actions>
        <ElButton link type="primary" @click="emit('select', 'past')">查看全部 {{ overview.counts.past }} 张</ElButton>
      </template>
      <UrgentRow
        v-for="task in past"
        :key="task.task_id"
        :tag="dayTag(task.days_to_due)"
        :tone="dayTone(task.days_to_due)"
        :title="title(task)"
        :note="`${task.status} · ${due(task)}`"
        @open="router.push(taskPage(task))"
      >
        <template #action><ActionLink :to="taskPage(task)" label="去看" :subject="task.task_number" /></template>
      </UrgentRow>
      <SectionState v-if="!past.length" text="没有过了交期的任务。" />
    </PagePanel>
    <PagePanel title="先买这几张的包材" note="交期早的在前" class="need-tasks" flush>
      <template v-if="need.length" #actions>
        <ElButton link type="primary" @click="emit('select', 'need')">查看全部 {{ overview.counts.need }} 项</ElButton>
      </template>
      <UrgentRow
        v-for="task in need"
        :key="task.task_id"
        :tag="dayTag(task.days_to_due)"
        :tone="dayTone(task.days_to_due)"
        :title="title(task)"
        :note="`${task.count} 项包材没买齐 · ${due(task)}`"
        @open="emit('select', 'need')"
      >
        <template #action>
          <ActionLink v-if="canBuy" :to="buyPage(task)" label="去下单" :subject="task.task_number" />
        </template>
      </UrgentRow>
      <SectionState
        v-if="!need.length"
        :text="overview.counts.need === null ? '当前账号没有查看包材采购的权限。' : '包材都买齐了。'"
      />
    </PagePanel>
  </div>
</template>

<style scoped>
.first-tasks {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container workbench (max-width: 760px) {
  .first-tasks {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
