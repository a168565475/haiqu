<script setup lang="ts">
import { computed, ref } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { SewingWorkbenchOverview } from '@/types/sewingOutsourcingWorkbench';
import SectionState from '../../components/section-state.vue';
import UnorderedRows from './unordered-rows.vue';

/** 排产要外发车缝、系统里还没有外协单的任务 */
const props = defineProps<{ overview: SewingWorkbenchOverview }>();
const TOP = 6;
const expanded = ref(false);
const tasks = computed(() => props.overview.unordered?.tasks ?? []);
const shown = computed(() => (expanded.value ? tasks.value : tasks.value.slice(0, TOP)));
const note = computed(() => {
  const late = props.overview.unordered?.late;
  return `${tasks.value.length} 张${late ? `，${late} 张已过计划车缝回货日` : ''}`;
});
</script>

<template>
  <PagePanel title="该开还没开外协单" :note="note" class="unordered-tasks" flush>
    <template v-if="tasks.length > TOP" #actions>
      <ElButton link type="primary" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起' : `查看全部 ${tasks.length} 张` }}
      </ElButton>
    </template>
    <UnorderedRows :tasks="shown" :as-of="overview.as_of" />
    <SectionState v-if="!tasks.length" text="要外发车缝的任务都开过外协单了。" />
  </PagePanel>
</template>
