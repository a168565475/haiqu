<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';

/** 手动完成采购 */
defineProps<{
  visible: boolean;
  groupNumber?: string;
  error: string;
  submitting: boolean;
  submittable: boolean;
  remarkTooLong: boolean;
}>();
const remark = defineModel<string>('remark', { required: true });
const emit = defineEmits<{ close: []; submit: [] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="visible"
    title="完成采购"
    :width="680"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
    :minimizable="false"
    :before-close="() => emit('close')"
    destroy-on-close
    @update:model-value="value => value || emit('close')"
  >
    <div class="flex-col gap-12px" data-testid="completion-dialog">
      <p>
        确认完成采购需求
        <strong>{{ groupNumber }}</strong>
        ？
      </p>
      <p class="text-secondary">
        已有到货且已发起的质检、退货均处理完毕后，即使未全部到货或未达到 BOM
        建议量，也可以完成采购。全部入库自动完成后，也可在此记录完成人、时间和备注。材料进度保留实际入库情况，完成后仍可新增采购批次。
      </p>
      <ElAlert v-if="error" :title="error" type="warning" :closable="false" />
      <ElForm label-position="top" @submit.prevent>
        <ElFormItem label="完成备注（可选）" :error="remarkTooLong ? '完成备注不能超过 2000 个字符。' : ''">
          <ElInput
            v-model="remark"
            data-testid="purchase-group-completion-remark"
            type="textarea"
            :rows="4"
            :maxlength="2000"
            show-word-limit
            :disabled="submitting"
            placeholder="可记录本次完成采购的说明"
          />
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="submitting" @click="emit('close')">取消</ElButton>
      <ElButton
        data-testid="purchase-group-completion-submit"
        type="primary"
        :loading="submitting"
        :disabled="!submittable || remarkTooLong"
        @click="emit('submit')"
      >
        确认完成
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
