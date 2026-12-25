<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue';
import { ArrowDown, Guide } from '@element-plus/icons-vue';
import { onGuideRequest } from '@/components/guide/guide-request';
import type { PlanCategory } from '@/types/productionScheduling';
import { guideTopics } from './guide-topics';
import type { GuideTopic } from './guide-topics';

/** “教我……”入口：只有一种就是按钮，有几种就点开选 */
const props = defineProps<{ topics: GuideTopic[]; category?: PlanCategory }>();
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
onGuideRequest(() => props.topics, start);
const visible = computed({
  get: () => Boolean(picked.value),
  set: open => {
    if (!open) picked.value = undefined;
  }
});
const single = computed(() => (props.topics.length === 1 ? props.topics[0] : undefined));
</script>

<template>
  <ElButton v-if="single" :icon="Guide" @click="start(single)">{{ guideTopics[single].title }}</ElButton>
  <ElDropdown v-else-if="topics.length" trigger="click" @command="start($event)">
    <ElButton :icon="Guide">
      教我操作
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-for="topic in topics" :key="topic" :command="topic">
          {{ guideTopics[topic].title }}
        </ElDropdownItem>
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
