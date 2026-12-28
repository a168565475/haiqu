<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import { Refresh } from '@element-plus/icons-vue';
import { fetchLocalSync, startLocalSync } from '@/api/local-production-sync';
import type { LocalSyncState } from '@/api/local-production-sync';

/** 只在本机开发服务里出现；正式站打包时整个组件都不带 */
const emit = defineEmits<{ synced: [] }>();

const pollInterval = 2000;
/** 换数据那一会儿后端会没空回话，连着这么多次问不到才算断了 */
const maxSilentPolls = 90;

const available = ref(false);
const running = ref(false);
const step = ref('');
let timer: ReturnType<typeof setTimeout> | undefined;
let silentPolls = 0;
let closed = false;

function duration(seconds: number) {
  return seconds < 60 ? `${seconds} 秒` : `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`;
}

function watchProgress() {
  clearTimeout(timer);
  if (!closed) timer = setTimeout(poll, pollInterval);
}

async function show(status: LocalSyncState) {
  running.value = status.state === 'running';
  step.value = status.step ?? '';
  if (running.value) {
    watchProgress();
    return;
  }
  if (status.state === 'done' && status.result) {
    const { tasks, boms, rows, files, seconds } = status.result;
    const attachments = files ? `，补了 ${files} 个附件` : '';
    emit('synced');
    await ElMessageBox.alert(
      `已换成正式站的数据：${tasks} 张生产任务单、${boms} 份 BOM，一共 ${rows} 条记录${attachments}，用了 ${duration(seconds)}。`,
      '同步完成',
      { type: 'success', confirmButtonText: '知道了' }
    ).catch(() => {});
  } else if (status.state === 'failed') {
    await fail(status.message);
  }
}

async function fail(message = '同步没有完成。') {
  running.value = false;
  await ElMessageBox.alert(message, '同步没有完成', { type: 'error', confirmButtonText: '知道了' }).catch(() => {});
}

async function poll() {
  let status: LocalSyncState;
  try {
    status = await fetchLocalSync();
  } catch {
    if (closed) return;
    silentPolls += 1;
    if (silentPolls < maxSilentPolls) watchProgress();
    else await fail('本机后端一直没有回话，不知道同步完了没有。请刷新页面再看。');
    return;
  }
  silentPolls = 0;
  if (!closed) await show(status);
}

async function start() {
  if (running.value) return;
  running.value = true;
  try {
    await ElMessageBox.confirm(
      '本机的数据会全部换成正式站现在的数据，本机录的测试数据会没有，不能恢复。正式站不受影响。',
      '同步正式站数据',
      { type: 'warning', confirmButtonText: '开始同步', cancelButtonText: '取消' }
    );
  } catch {
    running.value = false;
    return;
  }
  silentPolls = 0;
  try {
    await show(await startLocalSync());
  } catch {
    await fail('没有发起成功，本机数据没有改动。请重试。');
  }
}

onMounted(async () => {
  try {
    const status = await fetchLocalSync();
    if (closed) return;
    available.value = true;
    // 刷新页面后接着显示正在跑的那次；以前跑完的不再提。
    if (status.state === 'running') await show(status);
  } catch (cause) {
    // 没有这个接口就不显示按钮；只是一时没回话的，仍然让他能点。
    available.value = !closed && !(isAxiosError(cause) && [403, 404].includes(cause.response?.status ?? 0));
  }
});
onBeforeUnmount(() => {
  closed = true;
  clearTimeout(timer);
});
</script>

<template>
  <ElButton v-if="available" :icon="Refresh" :loading="running" :title="step || undefined" @click="start">
    {{ running ? '同步中' : '同步正式站数据' }}
  </ElButton>
</template>
