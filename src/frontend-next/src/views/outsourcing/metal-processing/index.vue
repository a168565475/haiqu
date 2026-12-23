<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Refresh } from '@element-plus/icons-vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import OperationDialog from './modules/operation-dialog.vue';
import SourceDetail from './modules/source-detail.vue';
import SourceList from './modules/source-list.vue';
import { useMetalSources } from './use-metal-sources';
import { useSourceOperation } from './use-source-operation';
import type { DialogMode } from './use-source-operation';

const router = useRouter();
const auth = useAuthStore();

const dialog = ref<DialogMode | null>(null);
const saving = ref(false);
const locked = computed(() => saving.value || dialog.value !== null);

const { source, loading, detailLoading, error, search, sourceStatus, filteredSources, selectSource, loadSources } =
  useMetalSources(locked);

const {
  dialogError,
  uncertainOutcome,
  contextLoading,
  sourceContext,
  sourceCompletionForm,
  sourceCloseForm,
  submitDisabled,
  canAct,
  resetDialog,
  openSourceOperation,
  submit
} = useSourceOperation({ source, dialog, saving, error, loadSources });

/** 没有委外加工列表权限的人，从哪张任务单进来就回到哪张 */
const backTarget = computed(() => {
  if (canOpenPage('workshop-outsourcing', auth)) return { label: '返回委外加工', to: '/workshop/outsourcing' };
  const taskId = source.value?.production_task_id;
  if (taskId) return { label: '返回生产任务', to: { name: 'production-task-detail', params: { taskId } } };
  return { label: '返回排产', to: { name: 'workshop-scheduling' } };
});
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-12px" aria-label="金工完成登记">
    <header class="h-32px flex-y-center shrink-0 gap-12px">
      <h1 class="text-20px font-600 leading-28px">金工完成登记</h1>
      <div class="ml-auto flex gap-8px">
        <ElButton @click="router.push(backTarget.to)">{{ backTarget.label }}</ElButton>
        <ElButton :icon="Refresh" :loading="loading" :disabled="locked" @click="loadSources">刷新</ElButton>
      </div>
    </header>
    <ElAlert v-if="error" class="shrink-0" :title="error" type="error" :closable="false" show-icon />
    <div class="grid grid-cols-[288px_minmax(0,1fr)] min-h-0 flex-1 gap-12px">
      <SourceList
        v-model:search="search"
        v-model:status="sourceStatus"
        :rows="filteredSources"
        :loading="loading"
        :selected-id="source?.issue_line_id"
        @select="selectSource"
      />
      <div
        v-loading="detailLoading"
        class="min-h-0 overflow-auto border-1 border-line rounded-8px border-solid bg-surface"
      >
        <SourceDetail
          v-if="source"
          :source="source"
          :can-register="canAct('source-completion')"
          :can-close="canAct('source-close')"
          :busy="loading || detailLoading"
          @operate="openSourceOperation"
        />
        <p v-else-if="!detailLoading" class="py-80px text-center text-secondary">请从左侧选择金工来源</p>
      </div>
    </div>
    <OperationDialog
      v-model:completion="sourceCompletionForm"
      v-model:closing="sourceCloseForm"
      :mode="dialog"
      :context="sourceContext"
      :context-loading="contextLoading"
      :saving="saving"
      :uncertain="uncertainOutcome"
      :submit-disabled="submitDisabled"
      :error="dialogError"
      @submit="submit"
      @close="resetDialog"
    />
  </section>
</template>
