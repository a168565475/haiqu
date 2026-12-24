<script setup lang="ts">
import { computed } from 'vue';
import { getSewingOverview } from '@/api/sewingOutsourcingWorkbench';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import SectionState from '@/views/workbench/components/section-state.vue';
import { useRequest } from '@/views/workbench/components/use-request';
import UnorderedRows from '@/views/workbench/sewing/modules/unordered-rows.vue';

/** 已经过了计划车缝回货日、系统里还没开外协单的任务 */
const emit = defineEmits<{ close: [] }>();
const { data, error, retry } = useRequest([], getSewingOverview, '加载没开单的任务');
const tasks = computed(() =>
  (data.value?.unordered?.tasks ?? []).filter(task => task.sewing_return_date < data.value!.as_of)
);
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    title="该开还没开的车缝外协单"
    :width="720"
    :min-width="300"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="!data" loading text="正在加载任务…" />
    <SectionState v-else-if="!tasks.length" text="该开的外协单都开过了。" />
    <template v-else>
      <div class="max-h-520px overflow-auto"><UnorderedRows :tasks="tasks" :as-of="data.as_of" /></div>
      <p class="mt-12px text-secondary">共 {{ tasks.length }} 张任务。线下已经发出去的，先核对再开单，免得重复发。</p>
    </template>
  </AppWindowDialog>
</template>
