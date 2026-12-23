<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue';
import { getRoleCardRecords } from '@/api/wecomWorkbench';
import { workbenchErrorMessage } from '@/utils/workbench';
import { useAuthStore } from '@/stores/auth';
import type { CardRecords } from '@/types/wecomWorkbench';
import { roleCards } from '@/views/workbench/wecomCardRoles';
import type { CardKind } from '@/views/workbench/wecomCardRoles';
import { directorWorkshop } from '../director-workshop';

/** 某一项待办的清单；换岗位或换指标时整个组件重建 */
const props = defineProps<{ kind: CardKind; metric: string }>();
const auth = useAuthStore();
const selected = computed(() => roleCards[props.kind].metrics.find(([key]) => key === props.metric));
const page = ref(1);
const reload = ref(0);
const records = shallowRef<CardRecords | null>(null);
const failure = ref('');

watch(
  [() => auth.identityGeneration, () => auth.identityReady, page, reload],
  async (_values, _previous, onCleanup) => {
    records.value = null;
    failure.value = '';
    if (!auth.identityReady) return;
    if (!selected.value || props.kind === 'warehouse') {
      failure.value = '当前岗位没有这项待办。';
      return;
    }
    const request = new AbortController();
    onCleanup(() => request.abort());
    try {
      const result = await getRoleCardRecords(
        props.kind,
        props.metric,
        page.value,
        request.signal,
        directorWorkshop(auth.user)
      );
      if (!request.signal.aborted) records.value = result;
    } catch (cause) {
      if (!request.signal.aborted) failure.value = workbenchErrorMessage(cause, '加载待办清单');
    }
  },
  { immediate: true }
);
</script>

<template>
  <main class="card-list mx-auto box-border max-w-720px w-full break-words px-12px pb-24px">
    <RouterLink
      class="min-h-44px inline-flex items-center text-primary"
      :to="{ name: 'role-workbench-webview', params: { metric: '' } }"
    >
      ‹ 返回工作台
    </RouterLink>
    <h1 class="mb-12px text-18px font-600">{{ selected?.[1] ?? '待办清单' }}</h1>
    <p v-if="failure" role="alert">
      {{ failure }}
      <ElButton v-if="selected" link type="primary" @click="reload += 1">重试</ElButton>
    </p>
    <p v-else-if="!records" class="text-secondary" role="status">正在读取明细…</p>
    <template v-else>
      <p v-if="!records.rows.length" class="py-24px text-center text-secondary">暂无记录</p>
      <ul v-else class="m-0 list-none border-1 border-line rounded-8px border-solid bg-surface p-0">
        <li v-for="(row, index) in records.rows" :key="index" class="grid gap-4px px-14px py-12px">
          <strong class="font-600">{{ row.title }}</strong>
          <span class="text-13px text-secondary">{{ row.detail }}</span>
        </li>
      </ul>
      <nav v-if="page > 1 || records.hasNext" class="mt-12px flex items-center justify-between gap-12px">
        <ElButton size="large" :disabled="page === 1" @click="page -= 1">上一页</ElButton>
        <span class="text-secondary">第 {{ page }} 页</span>
        <ElButton size="large" :disabled="!records.hasNext" @click="page += 1">下一页</ElButton>
      </nav>
      <a
        v-if="kind === 'worker' && metric === 'assignments'"
        class="mt-12px min-h-44px inline-flex items-center text-primary font-500"
        href="/m/attendance/punch"
      >
        去打卡报工 ›
      </a>
    </template>
  </main>
</template>

<style scoped>
li + li {
  border-top: 1px solid var(--erp-color-border);
}
</style>
