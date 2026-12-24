<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useDebounceFn } from '@vueuse/core';
import { ArrowRight, Search } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PlanCategory } from '@/types/productionScheduling';
import { guideState } from './guide-start';
import { guideTopics } from './guide-topics';
import type { GuideTarget, GuideTopic } from './guide-topics';
import { useGuideTasks } from './use-guide-tasks';

/** 各个引导的第一步：选一张真实的生产任务单，点一下就开始 */
const props = defineProps<{ topic: GuideTopic; category?: PlanCategory }>();
const visible = defineModel<boolean>({ required: true });
const router = useRouter();

const config = computed(() => guideTopics[props.topic]);

const { tabs, category, keyword, appliedKeyword, tasks, loading, error, load, changeCategory } = useGuideTasks(
  () => props.topic,
  () => props.category
);
const searchSoon = useDebounceFn(load, 300);

function start({ query }: GuideTarget) {
  visible.value = false;
  router.push({ name: config.value.route, query, state: guideState });
}

onMounted(load);
</script>

<template>
  <AppWindowDialog v-model="visible" :title="config.title" :width="680" :height="620" :minimizable="false">
    <div class="h-full flex-col gap-12px" data-testid="guide-task-picker">
      <p class="shrink-0 text-16px font-600">{{ config.question }}</p>
      <div class="flex shrink-0 flex-wrap gap-12px">
        <ElInput
          v-model="keyword"
          class="w-260px!"
          clearable
          :prefix-icon="Search"
          aria-label="生产任务单号"
          placeholder="打生产任务单号，几位就行"
          @input="searchSoon"
          @keydown.enter="load"
        />
        <ElRadioGroup
          v-if="tabs.length > 1"
          :model-value="category"
          aria-label="车间"
          @update:model-value="changeCategory($event as PlanCategory)"
        >
          <ElRadioButton v-for="tab in tabs" :key="tab.category" :value="tab.category" :label="tab.label" />
        </ElRadioGroup>
      </div>

      <div v-loading="loading" class="min-h-0 flex-1 overflow-auto" :aria-busy="loading">
        <div v-if="error" class="flex-col-center gap-12px p-32px" role="alert">
          <p>{{ error }}</p>
          <ElButton type="primary" @click="load">重试</ElButton>
        </div>
        <ul v-else-if="tasks.length" class="flex-col gap-8px">
          <li v-for="{ task, targets, status } in tasks" :key="task.id" class="task-row">
            <component
              :is="targets.length === 1 ? 'button' : 'div'"
              class="task-main"
              :type="targets.length === 1 ? 'button' : undefined"
              data-testid="guide-task"
              @click="targets.length === 1 && start(targets[0])"
            >
              <span class="min-w-0 flex-1">
                <strong class="block text-16px font-600 leading-24px">{{ task.taskNumber }}</strong>
                <span class="block text-14px text-secondary leading-22px">
                  {{ task.products }} · {{ task.specifications }} · {{ task.quantity }}
                </span>
              </span>
              <ElIcon v-if="targets.length === 1" :size="18"><ArrowRight /></ElIcon>
              <StatusTag v-else-if="!targets.length" v-bind="status" />
            </component>
            <div v-if="targets.length > 1" class="flex flex-wrap items-center gap-8px px-14px pb-12px">
              <span>做哪一项：</span>
              <ElButton v-for="target in targets" :key="target.key" @click="start(target)">{{ target.label }}</ElButton>
            </div>
          </li>
        </ul>
        <p v-else-if="!loading" class="p-32px text-center text-secondary">
          {{ appliedKeyword ? `没有找到单号含“${appliedKeyword}”的任务单，核对一下单号。` : config.empty }}
        </p>
      </div>
      <p v-if="!appliedKeyword && !error" class="shrink-0 text-secondary">{{ config.note }}</p>
    </div>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.task-row {
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
}

.task-main {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border: 0;
  border-radius: inherit;
  color: var(--erp-color-text-primary);
  background: none;
  font: inherit;
  text-align: left;
}

button.task-main {
  cursor: pointer;

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
  }
}
</style>
