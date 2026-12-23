<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import DetailHeader from '@/components/page/detail-header.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation';
import { workPriority, workStatus } from '@/views/tasks/factoryWorkPresentation';
import { workTone } from '../status-tone';
import { useWork } from './use-work';

const router = useRouter();
const { work, note, loading, saving, error, canReport, disabled, load, feedback } = useWork();

const history = computed(() => [...(work.value?.events || [])].reverse());
const facts = computed(() => {
  const current = work.value;
  if (!current) return [];
  return [
    ...(current.task_number ? [{ label: '工作单号', value: current.number }] : []),
    { label: '负责人', value: current.assignee },
    { label: '安排人', value: current.manager },
    { label: '优先级', value: workPriority[current.priority] },
    { label: '截止时间', value: `${shanghaiDateTime(current.due_at)}${current.overdue ? '（已逾期）' : ''}` },
    ...(current.submitted_at ? [{ label: '提交时间', value: shanghaiDateTime(current.submitted_at) }] : []),
    ...(current.completed_at ? [{ label: '完成时间', value: shanghaiDateTime(current.completed_at) }] : [])
  ];
});
const requirements = computed(() => {
  const current = work.value;
  if (!current) return [];
  const rows = [
    { title: '工作要求', text: current.description || '—' },
    { title: '验收标准', text: current.criteria || '—' }
  ];
  return current.result ? [...rows, { title: '提交结果', text: current.result }] : rows;
});
</script>

<template>
  <section class="factory-work h-full flex-col gap-12px overflow-auto" aria-label="工作详情" :aria-busy="loading">
    <DetailHeader
      class="flex-none"
      :title="work ? work.task_number || work.number : '工作详情'"
      :status="work && { label: workStatus[work.status], tone: workTone[work.status] }"
      :facts="facts"
    >
      <template #actions>
        <ElButton @click="router.push({ name: 'factory-work' })">返回</ElButton>
        <ElButton data-action="refresh" :loading="loading" :disabled="Boolean(saving)" @click="load">刷新</ElButton>
        <ElButton
          v-if="work?.can_feedback && work.status === 'PENDING'"
          data-action="accept"
          type="primary"
          :disabled="disabled"
          :loading="saving === 'accept'"
          @click="feedback('accept')"
        >
          确认接单
        </ElButton>
      </template>
    </DetailHeader>
    <ElAlert v-if="error" class="flex-none" type="error" :title="error" show-icon :closable="false">
      <ElButton link type="primary" @click="load">重新加载</ElButton>
    </ElAlert>
    <p v-if="loading && !work" class="text-secondary" role="status">正在加载工作详情…</p>

    <div v-if="work" class="content">
      <div class="grid gap-12px">
        <PagePanel :title="work.title">
          <div class="grid gap-14px">
            <div v-for="item in requirements" :key="item.title">
              <h3 class="mb-2px text-secondary">{{ item.title }}</h3>
              <p class="whitespace-pre-wrap break-words">{{ item.text }}</p>
            </div>
          </div>
        </PagePanel>
        <PagePanel v-if="canReport" title="工作反馈" class="feedback">
          <ElInput
            v-model="note"
            type="textarea"
            :rows="4"
            maxlength="1000"
            show-word-limit
            :disabled="Boolean(saving)"
            aria-label="工作反馈"
            placeholder="填写当前进度、遇到的阻碍或完成结果"
          />
          <div class="actions mt-12px flex flex-wrap gap-8px">
            <ElButton
              data-action="progress"
              :disabled="disabled || !note.trim()"
              :loading="saving === 'progress'"
              @click="feedback('progress')"
            >
              {{ work.status === 'BLOCKED' ? '已恢复，反馈进度' : '反馈进度' }}
            </ElButton>
            <ElButton
              data-action="blocked"
              :disabled="disabled || !note.trim()"
              :loading="saving === 'blocked'"
              @click="feedback('blocked')"
            >
              反馈阻碍
            </ElButton>
            <ElButton
              data-action="submit"
              type="primary"
              :disabled="disabled || !note.trim()"
              :loading="saving === 'submit'"
              @click="feedback('submit')"
            >
              提交结果待验收
            </ElButton>
          </div>
        </PagePanel>
      </div>
      <PagePanel title="处理记录" class="history">
        <ol v-if="history.length" class="m-0 list-none p-0">
          <li v-for="(event, index) in history" :key="index" class="py-10px">
            <span class="flex flex-wrap items-baseline gap-x-12px">
              <strong class="font-500">{{ event.actor }} {{ event.label }}</strong>
              <time class="text-12px text-secondary" :datetime="event.at">{{ shanghaiDateTime(event.at) }}</time>
            </span>
            <p v-if="event.note" class="whitespace-pre-wrap break-words">{{ event.note }}</p>
          </li>
        </ol>
        <p v-else class="text-secondary">暂无处理记录</p>
      </PagePanel>
    </div>
  </section>
</template>

<style scoped lang="scss">
.factory-work {
  container-type: inline-size;
}

.content {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
}

.actions .el-button {
  margin: 0;
}

li + li {
  border-top: 1px solid var(--erp-color-border);
}

@container (max-width: 860px) {
  .content {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
