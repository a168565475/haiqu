<script setup lang="ts">
import { computed } from 'vue';
import { fetchMyTodos } from '@/api/myTodos';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import PageState from '@/components/page/page-state.vue';
import { useRequest } from '@/views/workbench/components/use-request';
import TodoGroup from './modules/todo-group.vue';

const auth = useAuthStore();
const { data, error, retry, refresh } = useRequest([() => auth.identityGeneration], fetchMyTodos, '加载我的待办');
onPageReturn(refresh);

const sections = computed(() =>
  [
    { title: '等我办', groups: data.value?.groups.filter(group => !group.late) ?? [] },
    { title: '已经逾期', groups: data.value?.groups.filter(group => group.late) ?? [] }
  ].filter(section => section.groups.length)
);
</script>

<template>
  <PageState :loading="!data && !error" :error="data ? '' : error" error-title="我的待办加载失败" @retry="retry">
    <div v-if="data" class="h-full flex-col gap-20px overflow-auto">
      <p v-if="data.failed.length" class="text-danger" role="alert">
        这几类没有算出来：{{ data.failed.join('、') }}
        <ElButton link type="primary" @click="refresh">重新加载</ElButton>
      </p>
      <section v-for="section in sections" :key="section.title" class="flex-col gap-12px" :aria-label="section.title">
        <h1 class="text-16px font-600">{{ section.title }}</h1>
        <div class="groups">
          <TodoGroup v-for="group in section.groups" :key="group.label" :group="group" />
        </div>
      </section>
      <ElEmpty v-if="!sections.length && !data.failed.length" description="现在没有等着你办的事" />
    </div>
  </PageState>
</template>

<style scoped>
.groups {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 480px), 1fr));
  gap: 16px;
  align-items: start;
}
</style>
