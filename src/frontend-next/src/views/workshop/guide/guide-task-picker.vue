<script setup lang="ts">
import { computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useDebounceFn } from '@vueuse/core';
import type { PickerItem } from '@/components/guide/doc-guide';
import GuidePicker from '@/components/guide/guide-picker.vue';
import { guideState } from '@/components/guide/guide-start';
import type { PlanCategory } from '@/types/productionScheduling';
import { guideTopics } from './guide-topics';
import type { GuideTopic } from './guide-topics';
import { useGuideTasks } from './use-guide-tasks';

/** 车间各个引导的第一步：按车间选一张生产任务单 */
const props = defineProps<{ topic: GuideTopic; category?: PlanCategory; search?: string }>();
const visible = defineModel<boolean>({ required: true });
const router = useRouter();

const config = computed(() => guideTopics[props.topic]);

const { tabs, category, keyword, appliedKeyword, tasks, loading, error, load, changeCategory } = useGuideTasks(
  () => props.topic,
  () => props.category,
  props.search
);
const searchSoon = useDebounceFn(load, 300);

const items = computed<PickerItem[]>(() =>
  tasks.value.map(({ task, targets, status }) => ({
    key: task.id,
    title: task.taskNumber,
    note: `${task.products} · ${task.specifications} · ${task.quantity}`,
    choices: targets,
    status
  }))
);
const empty = computed(() =>
  appliedKeyword.value ? `没有找到单号含“${appliedKeyword.value}”的任务单，核对一下单号。` : config.value.empty
);

function start(item: PickerItem, choice: string) {
  const targets = tasks.value.find(({ task }) => task.id === item.key)?.targets;
  const target = targets?.find(({ key }) => key === choice);
  if (!target) return;
  visible.value = false;
  router.push({ name: config.value.route, query: target.query, state: guideState });
}

onMounted(load);
</script>

<template>
  <GuidePicker
    v-model="visible"
    v-model:keyword="keyword"
    :title="config.title"
    :question="config.question"
    search-label="生产任务单号"
    placeholder="打生产任务单号，几位就行"
    :items="items"
    :loading="loading"
    :error="error"
    :empty="empty"
    :note="appliedKeyword ? '' : config.note"
    @input="searchSoon"
    @load="load"
    @pick="start"
  >
    <template v-if="tabs.length > 1" #filters>
      <ElRadioGroup
        :model-value="category"
        aria-label="车间"
        @update:model-value="changeCategory($event as PlanCategory)"
      >
        <ElRadioButton v-for="tab in tabs" :key="tab.category" :value="tab.category" :label="tab.label" />
      </ElRadioGroup>
    </template>
  </GuidePicker>
</template>
