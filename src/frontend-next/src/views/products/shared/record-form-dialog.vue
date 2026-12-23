<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { RecordFormState } from './use-record-form';

/** 资料窗口的外框：读取失败、版本冲突、保存失败都在窗口里说明 */
const {
  state,
  width = 960,
  readonly
} = defineProps<{
  title: string;
  saveText: string;
  state: RecordFormState;
  width?: number;
  /** 只看不改：不显示保存 */
  readonly?: boolean;
}>();
defineSlots<{ default: () => unknown }>();
const visible = defineModel<boolean>({ required: true });

const { previousDraft, loading, optionsLoading, saving, detailError, optionsError, saveError, versionProblem } = state;
const { load, loadOptions, save, reloadLatest, restoreDraft, beforeClose, requestClose } = state;
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="title"
    :width="width"
    height="auto"
    destroy-on-close
    :before-close="beforeClose"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
  >
    <div v-if="detailError" class="flex-col-center gap-12px p-48px" role="alert">
      <strong>{{ detailError }}</strong>
      <ElButton type="primary" @click="load">重新读取</ElButton>
    </div>
    <div v-else v-loading="loading" class="flex-col gap-12px" :aria-busy="loading || optionsLoading">
      <ElAlert v-if="optionsError" type="error" :closable="false" show-icon>
        <template #title>
          {{ optionsError }}
          <ElButton link type="primary" @click="loadOptions">重试选项</ElButton>
        </template>
      </ElAlert>
      <ElAlert v-if="versionProblem" type="warning" :closable="false" show-icon>
        <template #title>
          {{ versionProblem }}
          <ElButton link type="primary" @click="reloadLatest">重新读取最新资料</ElButton>
        </template>
      </ElAlert>
      <ElAlert v-if="previousDraft && !loading" type="info" :closable="false" show-icon>
        <template #title>
          已读取最新资料，你刚才填写的旧草稿还没有保存。
          <ElButton link type="primary" @click="restoreDraft">恢复旧草稿</ElButton>
        </template>
      </ElAlert>
      <slot />
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="requestClose">{{ readonly ? '关闭' : '取消' }}</ElButton>
      <ElButton
        v-if="!readonly"
        type="primary"
        :loading="saving"
        :disabled="loading || Boolean(detailError)"
        @click="save"
      >
        {{ saveText }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
