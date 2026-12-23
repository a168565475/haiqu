<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { useSearchChannels } from '../use-search-channels';
import { useSearchPageContext } from '../use-search-page';
import XfindlyPanel from './xfindly-panel.vue';

const props = defineProps<{ channels: ReturnType<typeof useSearchChannels> }>();
const visible = defineModel<boolean>({ required: true });
const { busy } = useSearchPageContext();
const { channelEditing, channelError, channelForm, credentialForm, isFinder, oauthChannel, saveChannel } =
  props.channels;

const credentialLabels: Record<string, string> = {
  api_key: 'API Key',
  client_id: 'Client ID',
  client_secret: 'Client Secret'
};
const title = computed(() => (channelEditing.value ? `渠道设置：${channelEditing.value.name}` : '添加渠道'));
const unit = computed(() => (isFinder.value ? '次查询' : '次搜索'));
const saving = computed(() => busy.value === 'new-channel' || busy.value === channelEditing.value?.id);
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="title"
    :width="channelEditing?.oauth ? 980 : 560"
    :close-on-click-modal="false"
    :minimizable="false"
  >
    <ElAlert v-if="channelError" class="mb-12px!" type="error" show-icon :closable="false" :title="channelError" />
    <ElForm label-position="top" @submit.prevent>
      <template v-if="!channelEditing?.automated">
        <ElFormItem v-if="!channelEditing" label="类型">
          <ElRadioGroup v-model="channelForm.kind">
            <ElRadioButton value="IMPORT">导入名单</ElRadioButton>
            <ElRadioButton value="MANUAL">手动查询</ElRadioButton>
            <ElRadioButton value="EMAIL_FINDER">补邮箱</ElRadioButton>
          </ElRadioGroup>
        </ElFormItem>
        <div class="grid grid-cols-2 gap-x-16px">
          <ElFormItem label="名称" required>
            <ElInput v-model="channelForm.name" maxlength="100" :disabled="channelEditing?.is_builtin" />
          </ElFormItem>
          <ElFormItem label="网址">
            <ElInput v-model="channelForm.url" maxlength="500" placeholder="https://" />
          </ElFormItem>
        </div>
      </template>
      <template v-else>
        <XfindlyPanel v-if="channelEditing.oauth" :channel="oauthChannel" />
        <div v-if="channelEditing.credential_fields.length" class="grid grid-cols-2 gap-x-16px">
          <ElFormItem
            v-for="field in channelEditing.credential_fields"
            :key="field"
            :label="credentialLabels[field] || field"
          >
            <ElInput
              v-model="credentialForm[field]"
              type="password"
              show-password
              autocomplete="new-password"
              maxlength="500"
              :placeholder="channelEditing.has_credentials ? '已保存，不改就留空' : ''"
            />
          </ElFormItem>
        </div>
        <div class="flex flex-wrap gap-x-24px">
          <ElFormItem :label="`每天最多（${unit}，0 不限）`">
            <ElInputNumber v-model="channelForm.daily_limit" class="w-136px!" :min="0" :max="100000" />
          </ElFormItem>
          <ElFormItem :label="`每月最多（${unit}，0 不限）`">
            <ElInputNumber v-model="channelForm.monthly_limit" class="w-136px!" :min="0" :max="1000000" />
          </ElFormItem>
          <ElFormItem v-if="!isFinder" label="单价（美元 / 1000 次）">
            <ElInput v-model="channelForm.price_per_1k" class="w-136px!" />
          </ElFormItem>
        </div>
      </template>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="saveChannel">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
