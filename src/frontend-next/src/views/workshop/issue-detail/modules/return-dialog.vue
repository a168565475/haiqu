<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';

/** 仓库退回领料单，必须写原因 */
const visible = defineModel<boolean>({ required: true });
const reason = defineModel<string>('reason', { required: true });
defineProps<{ taskNumber?: string; issueNumber: string; acting: boolean }>();
const emit = defineEmits<{ submit: [] }>();
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="退回修改"
    :width="520"
    :close-on-click-modal="!acting"
    :close-on-press-escape="!acting"
    :show-close="!acting"
    destroy-on-close
  >
    <FactList
      class="mb-12px"
      :label-width="96"
      :facts="[
        { label: '生产任务单号', value: taskNumber },
        { label: '领料单号', value: issueNumber }
      ]"
    />
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem label="退回原因" required>
        <ElInput
          v-model="reason"
          type="textarea"
          :rows="4"
          aria-label="退回原因"
          maxlength="1000"
          show-word-limit
          autofocus
          placeholder="说明需要申请人核对或修改的内容"
        />
      </ElFormItem>
    </ElForm>
    <p class="text-secondary">退回后由申请人修改并重新提交，本次不会扣减库存。</p>
    <template #footer>
      <div class="flex justify-end gap-8px">
        <ElButton :disabled="acting" @click="visible = false">取消</ElButton>
        <ElButton type="primary" :loading="acting" @click="emit('submit')">确认退回</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
