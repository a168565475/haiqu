<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { providerName } from '../model-display';
import type { ModelKeysState } from '../use-model-keys';

const props = defineProps<{ keysState: ModelKeysState }>();
const { keyDialog, provider, closeKeyDialog, submitKeyDialog } = props.keysState;

const title = computed(
  () =>
    ({
      add: `添加 ${providerName(provider.value)} 的 API Key`,
      replace: `换 Key：${keyDialog.key?.name}`,
      balance: `记录余额：${keyDialog.key?.name}`
    })[keyDialog.mode]
);
</script>

<template>
  <AppWindowDialog
    :model-value="keyDialog.visible"
    :title="title"
    :width="560"
    :close-on-click-modal="false"
    :minimizable="false"
    @update:model-value="value => value || closeKeyDialog()"
  >
    <ElForm label-position="top" @submit.prevent>
      <div class="grid grid-cols-2 gap-x-16px">
        <ElFormItem v-if="keyDialog.mode === 'add'" label="名称">
          <ElInput v-model="keyDialog.name" maxlength="100" placeholder="如：主账号、备用账号" />
        </ElFormItem>
        <ElFormItem v-if="keyDialog.mode !== 'balance'" label="API Key" required>
          <ElInput
            v-model="keyDialog.apiKey"
            data-testid="api-key"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="`粘贴 ${providerName(provider)} 的 Key（sk- 开头）`"
          />
        </ElFormItem>
        <ElFormItem v-else label="OpenAI 后台显示的余额（美元）">
          <ElInputNumber
            v-model="keyDialog.balance"
            aria-label="当前余额"
            :min="0"
            :precision="2"
            :controls="false"
            placeholder="0.00"
          />
        </ElFormItem>
      </div>
    </ElForm>
    <ElAlert v-if="keyDialog.error" type="error" show-icon :closable="false" :title="keyDialog.error" />
    <template #footer>
      <ElButton @click="closeKeyDialog">取消</ElButton>
      <ElButton type="primary" data-testid="save-key" :loading="keyDialog.saving" @click="submitKeyDialog">
        保存
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
