<script setup lang="ts">
import { computed } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import type { ModelClient } from '@/api/ai-models';
import PagePanel from '@/components/page/page-panel.vue';
import { useModelKeys } from '../use-model-keys';
import type { ModelSettingsState } from '../use-model-settings';
import KeyDialog from './key-dialog.vue';
import KeyTable from './key-table.vue';
import TestResult from './test-result.vue';

/** 获客用哪家：默认 OpenAI，可以随时换来换去；要上网搜的只有 OpenAI 能做，换了也还是它 */
const props = defineProps<{ state: ModelSettingsState; client: ModelClient }>();
const { form, settings, canEdit, saving, testing, testResult, testedKey, save } = props.state;
const keysState = useModelKeys(props.client, props.state, 'deepseek');
const { keys } = keysState;

const chosen = computed(() => form.write_provider === 'deepseek');
const withoutKey = computed(
  () => settings.value?.write_provider === 'deepseek' && !keys.value.some(key => key.is_active)
);
const shownResult = computed(() => (keys.value.some(key => key.id === testedKey.value) ? testResult.value : null));
</script>

<template>
  <PagePanel title="用哪家">
    <template v-if="canEdit" #actions>
      <ElButton type="primary" data-testid="save-writer" :loading="saving" :disabled="!!testing" @click="save()">
        保存
      </ElButton>
    </template>
    <div class="flex-col gap-12px">
      <ElAlert
        v-if="withoutKey"
        type="warning"
        show-icon
        :closable="false"
        title="DeepSeek 没有可用的 Key，获客写信、检查、翻译现在都用不了。请添加或启用一个，或者换回 OpenAI。"
      />
      <TestResult v-if="shownResult" :result="shownResult" />
      <ElRadioGroup v-model="form.write_provider" aria-label="用哪家" :disabled="!canEdit">
        <ElRadio value="openai">OpenAI</ElRadio>
        <ElRadio value="deepseek">DeepSeek</ElRadio>
      </ElRadioGroup>
      <template v-if="chosen">
        <ul class="list-disc pl-16px leading-24px">
          <li>写信、检查、翻译、看回信、核验官网这些，都用 DeepSeek Flash</li>
          <li>找客户、背调、找联系人要上网搜，只有 OpenAI 能做，还是用它的 Key；OpenAI 没余额就用不了</li>
          <li>AI 写的回信、超级开发信和译文，试用时出过错，页面上会提醒业务员仔细看</li>
        </ul>
        <div class="flex-y-center justify-between">
          <h4 class="font-600">DeepSeek 的 API Key</h4>
          <ElButton v-if="canEdit" type="primary" plain :icon="Plus" @click="keysState.openKeyDialog('add')">
            添加 Key
          </ElButton>
        </div>
        <KeyTable :state="state" :keys-state="keysState" />
      </template>
    </div>
    <KeyDialog :keys-state="keysState" />
  </PagePanel>
</template>
