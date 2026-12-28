<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { providerName } from '../model-display';
import type { ModelModule } from '../use-ai-models';
import type { KeyDialogState } from '../use-key-dialog';

const props = defineProps<{ state: KeyDialogState; modules: ModelModule[] }>();
const { dialog, current, close, submit } = props.state;

const title = computed(
  () =>
    ({ add: '添加 Key', replace: `换 Key：${dialog.key?.name}`, balance: `记录余额：${dialog.key?.name}` })[dialog.mode]
);
</script>

<template>
  <AppWindowDialog
    :model-value="dialog.visible"
    :title="title"
    :width="560"
    :close-on-click-modal="false"
    :minimizable="false"
    @update:model-value="value => value || close()"
  >
    <ElForm label-position="top" @submit.prevent>
      <div class="grid grid-cols-2 gap-x-16px">
        <template v-if="dialog.mode === 'add'">
          <ElFormItem label="给谁用">
            <ElRadioGroup v-model="dialog.module" aria-label="给谁用">
              <ElRadio v-for="item in modules" :key="item.key" :value="item.key">{{ item.title }}</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
          <ElFormItem label="哪家">
            <ElRadioGroup v-model="dialog.provider" aria-label="哪家">
              <ElRadio value="deepseek">DeepSeek</ElRadio>
              <ElRadio value="openai">OpenAI</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
          <ElFormItem label="名称">
            <ElInput
              v-model="dialog.name"
              maxlength="100"
              :placeholder="`不填就叫 ${current().keys.defaultName(dialog.provider)}`"
            />
          </ElFormItem>
        </template>
        <ElFormItem v-if="dialog.mode !== 'balance'" label="API Key" required>
          <ElInput
            v-model="dialog.apiKey"
            data-testid="api-key"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="`粘贴 ${providerName(dialog.provider)} 的 Key（sk- 开头）`"
          />
        </ElFormItem>
        <ElFormItem v-else label="OpenAI 后台显示的余额（美元）">
          <ElInputNumber
            v-model="dialog.balance"
            aria-label="当前余额"
            :min="0"
            :precision="2"
            :controls="false"
            placeholder="0.00"
          />
        </ElFormItem>
      </div>
    </ElForm>
    <ElAlert v-if="dialog.error" type="error" show-icon :closable="false" :title="dialog.error" />
    <template #footer>
      <ElButton @click="close">取消</ElButton>
      <ElButton type="primary" data-testid="save-key" :loading="dialog.saving" @click="submit">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
