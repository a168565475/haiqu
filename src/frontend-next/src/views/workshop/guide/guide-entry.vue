<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue';
import { ArrowDown, Guide } from '@element-plus/icons-vue';
import { onGuideRequest } from '@/components/guide/guide-request';
import type { PlanCategory } from '@/types/productionScheduling';
import { guideTopics } from './guide-topics';
import type { GuideTopic } from './guide-topics';

/** “教我……”入口：只有一种就是按钮，有几种就点开选 */
const props = defineProps<{
  topics: GuideTopic[];
  category?: PlanCategory;
  /** 不用先选任务单的引导，点了交给页面开始 */
  extras?: Array<{ key: string; title: string }>;
}>();
const emit = defineEmits<{ extra: [key: string] }>();
/** 点了才加载 */
const GuideTaskPicker = defineAsyncComponent(() => import('./guide-task-picker.vue'));

const picked = ref<GuideTopic>();
const keyword = ref('');
/** 窗口开着时又要求一次，要重新打开，按新的单号找 */
const opened = ref(0);
function start(topic: string, search = '') {
  keyword.value = search;
  opened.value += 1;
  picked.value = topic as GuideTopic;
}
const visible = computed({
  get: () => Boolean(picked.value),
  set: open => {
    if (!open) picked.value = undefined;
  }
});
const items = computed(() => [
  ...props.topics.map(key => ({ key: key as string, title: guideTopics[key].title })),
  ...(props.extras ?? [])
]);
const single = computed(() => (items.value.length === 1 ? items.value[0] : undefined));

/** 不用先选任务单的交给页面，别的弹窗口选 */
function choose(key: string, search = '') {
  if (props.extras?.some(item => item.key === key)) emit('extra', key);
  else start(key, search);
}
onGuideRequest(() => items.value.map(({ key }) => key), choose);
</script>

<template>
  <ElButton v-if="single" :icon="Guide" @click="choose(single.key)">{{ single.title }}</ElButton>
  <ElDropdown v-else-if="items.length" trigger="click" @command="choose($event)">
    <ElButton :icon="Guide">
      教我操作
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-for="item in items" :key="item.key" :command="item.key">{{ item.title }}</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <GuideTaskPicker
    v-if="picked"
    :key="opened"
    v-model="visible"
    :topic="picked"
    :category="category"
    :search="keyword"
  />
</template>
