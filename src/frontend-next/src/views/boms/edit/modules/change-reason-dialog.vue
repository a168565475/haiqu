<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BomChangeTable from '@/components/boms/bom-change-table.vue';
import { injectBomEditor } from '../use-bom-editor';

/** 再确认时写为什么改；改了什么由系统列出来 */
const { changeRequest, changeReason, answerChangeReason } = injectBomEditor();
</script>

<template>
  <AppWindowDialog
    v-if="changeRequest"
    :model-value="true"
    :title="`这次改了 ${changeRequest.changes.length} 处，写明为什么改`"
    :width="860"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    @update:model-value="value => value || answerChangeReason(false)"
  >
    <BomChangeTable :changes="changeRequest.changes" />
    <ElForm class="mt-16px" label-position="top" @submit.prevent>
      <ElFormItem label="为什么改" required class="mb-0!">
        <ElInput
          v-model="changeReason"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
          aria-label="为什么改"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton @click="answerChangeReason(false)">取消</ElButton>
        <ElButton class="ml-0!" type="primary" :disabled="!changeReason.trim()" @click="answerChangeReason(true)">
          确认 BOM
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
