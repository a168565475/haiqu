<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue';
import { onPageReturn } from '@/composables/usePageActive';
import type { ProductionDashboardRole } from '@/types/productionDashboard';
import DueDayDialog from './modules/due-day-dialog.vue';
import ExecutiveBoard from './modules/executive-board.vue';
import FilterBar from './modules/filter-bar.vue';
import OwnerBoard from './modules/owner-board.vue';
import WorkshopBoard from './modules/workshop-board.vue';
import { useDashboard } from './use-dashboard';
import { useDueDay } from './use-due-day';
import { useFullscreen } from './use-fullscreen';

/** 生产负责人、管理层、车间三个岗位共用同一份生产数据，各看各的重点 */
const props = defineProps<{ role: ProductionDashboardRole }>();

const titles: Record<ProductionDashboardRole, string> = {
  owner: '生产负责人工作台',
  executive: '生产总览',
  workshop: '车间主管工作台'
};
const root = useTemplateRef<HTMLElement>('root');
const showOverviewFilters = ref(false);
const dashboard = useDashboard(() => props.role);
const {
  data,
  loading,
  requestError,
  form,
  category,
  focus,
  pageState,
  updated,
  load,
  applyFilters,
  reset,
  selectFocus,
  selectCategory
} = dashboard;
// 去处理完任务再回来，先显示旧数据，读到新的再换
onPageReturn(() => load());
const dueDay = useDueDay(dashboard);
const { dateDialog, openDay } = dueDay;
const { fullscreen, fullscreenError, toggleFullscreen } = useFullscreen(root);
watch(
  () => props.role,
  () => {
    if (fullscreen.value) toggleFullscreen();
  }
);

const notice = computed(() => {
  if (pageState.value === 'forbidden') {
    return {
      title: '暂无生产工作台查看权限',
      text: '当前账号没有相应生产数据的查看权限，请联系管理员。',
      action: ''
    };
  }
  if (pageState.value === 'error') {
    return { title: '生产信息暂时无法加载', text: requestError.value, action: '重试加载' };
  }
  // 总览即使全部为空也保留各区块，看得出是哪一块没有数据
  if (pageState.value === 'empty' && props.role !== 'executive') {
    return {
      title: '当前范围没有生产记录',
      text: '可以调整交期、状态或关键词后重试。',
      action: '重置筛选'
    };
  }
  return null;
});
const retry = () => (pageState.value === 'empty' ? reset() : load());
</script>

<template>
  <section
    ref="root"
    class="production-dashboard h-full flex-col gap-12px overflow-auto"
    :class="{ 'is-fullscreen': fullscreen }"
    data-testid="production-dashboard"
    :data-role="role"
    :data-state="pageState"
    :aria-label="titles[role]"
    :aria-busy="loading"
  >
    <header class="flex flex-none flex-wrap items-center gap-12px">
      <h1 class="text-20px font-600 leading-28px">{{ titles[role] }}</h1>
      <div class="ml-auto flex items-center gap-12px">
        <span v-if="updated" class="text-secondary">更新于 {{ updated }}</span>
        <ElButton
          v-if="role === 'executive'"
          :aria-expanded="showOverviewFilters"
          @click="showOverviewFilters = !showOverviewFilters"
        >
          筛选
        </ElButton>
        <ElButton data-testid="production-refresh" :disabled="loading" @click="load()">
          {{ loading ? '刷新中…' : '刷新' }}
        </ElButton>
        <ElButton v-if="role === 'workshop'" data-testid="production-fullscreen" @click="toggleFullscreen">
          {{ fullscreen ? '退出全屏' : '现场全屏' }}
        </ElButton>
      </div>
    </header>

    <FilterBar
      v-show="role !== 'executive' || showOverviewFilters"
      v-model="form"
      :with-date="role === 'workshop'"
      @search="applyFilters"
      @reset="reset"
    />

    <ElAlert v-if="fullscreenError" class="flex-none" type="error" :title="fullscreenError" :closable="false" />
    <ElAlert
      v-if="pageState === 'stale'"
      class="flex-none"
      type="warning"
      :closable="false"
      data-testid="production-stale"
    >
      <template #title>
        <strong>{{ requestError ? '刷新失败' : '数据已过期' }}</strong>
        ，当前保留上次快照
        <template v-if="updated">（{{ updated }}）</template>
        ，请刷新后再判断任务进展。
        <ElButton link type="primary" :disabled="loading" @click="load()">重新加载</ElButton>
      </template>
    </ElAlert>

    <p v-if="pageState === 'loading'" class="page-state text-secondary" role="status">正在读取生产信息…</p>
    <div v-else-if="notice" class="page-state" role="status">
      <strong class="text-15px font-600">{{ notice.title }}</strong>
      <p class="text-secondary">{{ notice.text }}</p>
      <ElButton v-if="notice.action" type="primary" data-testid="production-retry" @click="retry">
        {{ notice.action }}
      </ElButton>
    </div>
    <template v-else-if="data">
      <OwnerBoard v-if="role === 'owner'" :data="data" :focus="focus" :loading="loading" @select-focus="selectFocus" />
      <ExecutiveBoard v-else-if="role === 'executive'" :data="data" @open-day="openDay" />
      <WorkshopBoard v-else :data="data" :category="category" :loading="loading" @select-category="selectCategory" />
    </template>

    <DueDayDialog v-if="dateDialog" :due-day="dueDay" />
  </section>
</template>

<style scoped lang="scss">
.production-dashboard {
  container: workbench / inline-size;

  &.is-fullscreen {
    padding: 16px;
    background: var(--erp-color-page);
  }
}

.page-state {
  display: flex;
  min-height: 240px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 24px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  text-align: center;
}
</style>
