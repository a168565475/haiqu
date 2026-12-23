<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ChatDotRound, Refresh } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import MailboxPanel from './modules/mailbox-panel.vue';
import SendPanel from './modules/send-panel.vue';
import TaskCards from './modules/task-cards.vue';
import WeeklyReportDialog from './modules/weekly-report-dialog.vue';
import WorkList from './modules/work-list.vue';
import { useWorkbench } from './use-workbench';
import { ago, greetingText, runningJobs, todayText } from './workbench-display';

const router = useRouter();
const { can, canView, data, weekly, loading, errorMessage, tab, tasks, doneCount, chooseTab, load, loadWeekly, start } =
  useWorkbench();

const weeklyVisible = ref(false);
const busyJobs = computed(() => runningJobs(data.value?.jobs));
const weekRange = computed(() => {
  const stats = weekly.value?.report?.stats;
  return stats ? [stats.week_start, stats.week_end].map(day => day.slice(5).replace('-', '/')).join(' – ') : '';
});

const go = (name: string, query: Record<string, string> = {}) => router.push({ name, query });

function searchFromReport(query: Record<string, string>) {
  weeklyVisible.value = false;
  go('outreach-search', query);
}

onMounted(start);
</script>

<template>
  <ElEmpty v-if="!canView" description="当前账号无权查看获客工作台" :image-size="72" />
  <section
    v-else
    v-loading="loading && !data"
    class="h-full min-h-0 flex-col gap-12px overflow-auto"
    aria-label="今日工作台"
  >
    <header class="flex flex-wrap items-center gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ greetingText() }}{{ data?.name ? `，${data.name}` : '' }}</h1>
      <span class="text-secondary">{{ todayText() }}</span>
      <template v-if="data">
        <span class="text-secondary">{{ data.scope === 'all' ? '全部业务员' : '我的客户' }}</span>
        <span class="text-secondary">今天的任务 {{ doneCount }} / {{ tasks.length }} 已完成</span>
      </template>
      <div class="ml-auto flex gap-12px">
        <ElButton :icon="Refresh" :loading="loading" @click="load()">刷新</ElButton>
        <ElButton
          v-if="can('outreach.add_assistantthread')"
          type="primary"
          :icon="ChatDotRound"
          @click="go('outreach-assistant')"
        >
          问业务助手
        </ElButton>
      </div>
    </header>

    <ElAlert
      v-if="errorMessage"
      class="shrink-0"
      :title="errorMessage"
      type="error"
      show-icon
      :closable="false"
      data-testid="workbench-error"
    />

    <template v-if="data">
      <TaskCards class="shrink-0" :tasks="tasks" @open="router.push($event.route)" />

      <div class="columns">
        <WorkList :data="data" :tasks="tasks" :tab="tab" @choose="chooseTab" />

        <aside class="min-w-0 flex-col gap-12px">
          <SendPanel :sending="data.sending" />
          <MailboxPanel :mailboxes="data.mailboxes" :can-set="can('mailer.view_sendsettings')" />

          <PagePanel v-if="weekly && (weekly.report || weekly.can_generate)" title="每周简报" :note="weekRange">
            <template #actions>
              <ElButton link type="primary" @click="weeklyVisible = true">
                {{ weekly.report ? '看简报' : '生成' }}
              </ElButton>
            </template>
            <template v-if="weekly.report">
              <p class="text-secondary">
                发 {{ weekly.report.stats.totals.sent }} · 回 {{ weekly.report.stats.totals.replies }} · 有兴趣
                {{ weekly.report.stats.totals.hot }}
              </p>
              <p class="line-clamp-4 mt-4px">{{ weekly.report.summary_zh }}</p>
            </template>
            <p v-else class="text-secondary">还没有简报</p>
          </PagePanel>

          <PagePanel v-if="busyJobs.length" title="后台进行中">
            <ul class="flex-col gap-6px">
              <li v-for="job in busyJobs" :key="job.label" class="flex justify-between">
                {{ job.label }}
                <strong class="font-600">{{ job.count }}</strong>
              </li>
            </ul>
          </PagePanel>

          <PagePanel v-if="can('outreach.view_assistantthread') && data.assistant.length" title="最近问过助手">
            <template #actions>
              <ElButton link type="primary" @click="go('outreach-assistant')">全部</ElButton>
            </template>
            <ul class="flex-col gap-6px">
              <li v-for="item in data.assistant" :key="item.id" class="flex gap-12px">
                <RouterLink
                  class="min-w-0 flex-1 ellipsis-text hover:underline"
                  :to="{ name: 'outreach-assistant', query: { thread: item.id } }"
                  :title="item.title"
                >
                  {{ item.title }}
                </RouterLink>
                <span class="shrink-0 text-secondary">{{ ago(item.updated_at) }}</span>
              </li>
            </ul>
          </PagePanel>
        </aside>
      </div>
    </template>

    <WeeklyReportDialog v-if="weekly" v-model="weeklyVisible" @search="searchFromReport" @generated="loadWeekly" />
  </section>
</template>

<style scoped lang="scss">
.columns {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 1fr) 340px;
}

@media (width <= 1100px) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
