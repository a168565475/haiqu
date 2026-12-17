<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { ArrowLeft, Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { fetchFactoryWork, postFactoryFeedback } from '@/api/factoryWork'
import { onPageReturn } from '@/composables/usePageActive'
import type { FactoryWork, FactoryWorkAction } from '@/types/factoryWork'
import { createClientUuid } from '@/utils/clientUuid'
import { taskRequestMessage } from '@/utils/taskFeedback'
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation'
import { statusTone, workPriority, workStatus } from './factoryWorkPresentation'

const route = useRoute()
const router = useRouter()
const work = ref<FactoryWork>()
const etag = ref('')
const note = ref('')
const loading = ref(false)
const saving = ref<FactoryWorkAction>()
const error = ref('')
const canReport = computed(() => work.value?.can_feedback && ['IN_PROGRESS', 'BLOCKED'].includes(work.value.status))
const history = computed(() => [...(work.value?.events || [])].reverse())
const disabled = computed(() => loading.value || !!saving.value || !etag.value)
const messages = {
  accept: '已接单', progress: '进度已反馈', blocked: '已反馈阻碍', submit: '结果已提交，等待厂长验收',
}
let request = 0
let retry: { signature: string; key: string } | undefined

function display(response: Awaited<ReturnType<typeof fetchFactoryWork>>) {
  work.value = response.data
  etag.value = response.etag
  error.value = !etag.value && work.value.can_feedback ? '未获取到工作版本，请刷新后操作。' : ''
}

async function load() {
  if (saving.value) return
  const current = ++request
  loading.value = true
  error.value = ''
  try {
    const response = await fetchFactoryWork(String(route.params.id))
    if (current === request) display(response)
  } catch (cause) {
    if (current !== request) return
    work.value = undefined
    error.value = taskRequestMessage(cause)
  } finally {
    if (current === request) loading.value = false
  }
}

async function feedback(action: FactoryWorkAction) {
  if (!work.value?.can_feedback || disabled.value) return
  const message = action === 'accept' ? '' : note.value.trim()
  if (action === 'accept' ? work.value.status !== 'PENDING' : !canReport.value || !message) return
  const current = ++request
  const id = work.value.id
  saving.value = action
  error.value = ''
  try {
    // 网络中断后以原内容重试沿用同一键，不重复登记进度。
    const signature = JSON.stringify([id, etag.value, action, message])
    if (retry?.signature !== signature) retry = { signature, key: createClientUuid() }
    const response = await postFactoryFeedback(id, action, message, etag.value, retry.key)
    if (current !== request) return
    display(response)
    retry = undefined
    note.value = ''
    ElMessage.success(messages[action])
  } catch (cause) {
    if (current !== request) return
    const status = isAxiosError(cause) && cause.response?.status
    if (status && [401, 403, 404].includes(status)) work.value = undefined
    if (status && [409, 412, 428].includes(status)) etag.value = ''
    error.value = taskRequestMessage(cause)
  } finally {
    if (current === request) saving.value = undefined
  }
}

watch(() => route.params.id, () => {
  note.value = etag.value = ''
  work.value = undefined
  saving.value = undefined
  retry = undefined
  void load()
}, { immediate: true })
onPageReturn(load)
onBeforeUnmount(() => { request++ })
</script>

<template>
  <section class="factory-work-detail" :aria-busy="loading">
    <header class="toolbar">
      <el-button :icon="ArrowLeft" @click="router.push({ name: 'factory-work' })">我的工作</el-button>
      <el-button :icon="Refresh" :loading="loading" :disabled="!!saving" @click="load">刷新</el-button>
    </header>
    <el-alert v-if="error" type="error" :title="error" show-icon :closable="false">
      <el-button link type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <p v-if="loading && !work" role="status">正在加载工作详情…</p>
    <template v-if="work">
      <section class="surface">
        <div class="heading">
          <h1>{{ work.task_number || work.number }}</h1>
          <el-tag :type="statusTone[work.status]">{{ workStatus[work.status] }}</el-tag>
          <el-tag v-if="work.overdue" type="danger">已逾期</el-tag>
        </div>
        <h2>{{ work.title }}</h2>
        <dl>
          <div v-if="work.task_number"><dt>工作单号</dt><dd>{{ work.number }}</dd></div>
          <div><dt>负责人</dt><dd>{{ work.assignee }}</dd></div>
          <div><dt>安排人</dt><dd>{{ work.manager }}</dd></div>
          <div><dt>优先级</dt><dd>{{ workPriority[work.priority] }}</dd></div>
          <div><dt>截止时间</dt><dd :class="{ overdue: work.overdue }">{{ shanghaiDateTime(work.due_at) }}</dd></div>
          <div v-if="work.submitted_at"><dt>提交时间</dt><dd>{{ shanghaiDateTime(work.submitted_at) }}</dd></div>
          <div v-if="work.completed_at"><dt>完成时间</dt><dd>{{ shanghaiDateTime(work.completed_at) }}</dd></div>
        </dl>
      </section>
      <div class="content">
        <section class="surface instructions">
          <h2>工作要求</h2>
          <p>{{ work.description || '—' }}</p>
          <h2>验收标准</h2>
          <p>{{ work.criteria || '—' }}</p>
          <template v-if="work.result">
            <h2>提交结果</h2>
            <p>{{ work.result }}</p>
          </template>
          <el-button v-if="work.can_feedback && work.status === 'PENDING'" type="primary" :disabled="disabled"
            :loading="saving === 'accept'" @click="feedback('accept')">确认接单</el-button>
          <template v-else-if="canReport">
            <h2>工作反馈</h2>
            <el-input v-model="note" type="textarea" :rows="4" maxlength="1000" show-word-limit :disabled="!!saving"
              aria-label="工作反馈" placeholder="填写当前进度、遇到的阻碍或完成结果" />
            <div class="actions">
              <el-button :disabled="disabled || !note.trim()" :loading="saving === 'progress'" @click="feedback('progress')">
                {{ work.status === 'BLOCKED' ? '已恢复，反馈进度' : '反馈进度' }}
              </el-button>
              <el-button :disabled="disabled || !note.trim()" :loading="saving === 'blocked'" @click="feedback('blocked')">反馈阻碍</el-button>
              <el-button type="primary" :disabled="disabled || !note.trim()" :loading="saving === 'submit'" @click="feedback('submit')">提交结果待验收</el-button>
            </div>
          </template>
        </section>
        <section class="surface history">
          <h2>处理记录</h2>
          <ol v-if="history.length">
            <li v-for="(event, index) in history" :key="index">
              <strong>{{ event.actor }} {{ event.label }}</strong>
              <time :datetime="event.at">{{ shanghaiDateTime(event.at) }}</time>
              <p v-if="event.note">{{ event.note }}</p>
            </li>
          </ol>
          <p v-else>暂无处理记录</p>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/theme/detail' as detail;

.factory-work-detail {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  .surface { @include detail.surface; padding: 16px; }
  .toolbar, .heading, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .toolbar { justify-content: space-between; }
  .heading, .actions { margin-block-end: 8px; }
  .actions { margin-block: 12px 0; }
  .el-button { margin: 0; }
  h1, h2, p, dd, ol { margin: 0; }
  h2 { font-size: 16px; }
  dl { display: flex; flex-wrap: wrap; gap: 10px 36px; margin: 14px 0 0; }
  dt, time { color: var(--erp-color-text-secondary); font-size: 12px; }
  dd { font-weight: 600; }
  .overdue { color: var(--erp-color-danger); }
  p { margin-top: 6px; white-space: pre-wrap; }
  .content { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; gap: 14px; }
  .instructions p:not(:last-child) { margin-bottom: 20px; }
  .el-textarea { margin-top: 8px; }
  ol { list-style: none; padding: 0; }
  li { padding: 12px 0; }
  li + li { border-top: 1px solid var(--erp-color-border); }
  li:last-child { padding-bottom: 0; }
  time { display: block; }
  @media (max-width: 920px) { .content { grid-template-columns: minmax(0, 1fr); } }
}
</style>
