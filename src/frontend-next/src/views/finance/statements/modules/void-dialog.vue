<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { StatementVoid } from '../use-statement-void';

/** 作废对账单，必须填写原因 */
const props = defineProps<{ voiding: StatementVoid }>();
const { voidOpen, voidRecord, voidReason, voidError, voidBusy, closeVoid, submitVoid } = props.voiding;
</script>

<template>
  <AppWindowDialog
    v-model="voidOpen"
    title="作废对账单"
    :width="560"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="closeVoid"
  >
    <div class="flex-col gap-12px">
      <h3 class="text-14px font-600">{{ voidRecord?.number || '读取对账单…' }}</h3>
      <ElAlert title="仅无有效收款时可作废；释放产品行占用，保留历史记录。" type="warning" :closable="false" />
      <ElAlert v-if="voidRecord?.blocked_reason" :title="voidRecord.blocked_reason" type="warning" :closable="false" />
      <ElAlert v-if="voidError" :title="voidError" type="error" :closable="false" show-icon />
      <ElForm label-position="top" @submit.prevent>
        <ElFormItem label="作废原因" required>
          <ElInput
            v-model="voidReason"
            aria-label="作废原因"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            :disabled="voidBusy"
          />
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="voidBusy" @click="closeVoid">取消</ElButton>
      <ElButton type="danger" :loading="voidBusy" :disabled="!voidRecord?.can_void" @click="submitVoid">
        确认作废
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
