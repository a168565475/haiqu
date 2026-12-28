<script setup lang="ts">
import { computed } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import type { ModelClient } from '@/api/ai-models';
import PagePanel from '@/components/page/page-panel.vue';
import { useModelKeys } from '../use-model-keys';
import { reasoningLabel } from '../model-display';
import type { ModelSettingsState } from '../use-model-settings';
import KeyDialog from './key-dialog.vue';
import KeyTable from './key-table.vue';
import ModelCards from './model-cards.vue';
import TestResult from './test-result.vue';

/** 写信这些、上网搜各选一家：默认都是 OpenAI，可以随时换来换去；两样共用同一个 DeepSeek Key */
const props = defineProps<{ state: ModelSettingsState; client: ModelClient }>();
const { page, form, settings, canEdit, saving, testing, testResult, testedKey, save } = props.state;
const keysState = useModelKeys(props.client, props.state, 'deepseek');
const { keys } = keysState;

const writing = computed(() => form.write_provider === 'deepseek');
const searching = computed(() => form.search_provider === 'deepseek');
const models = computed(() => page.value?.deepseek_models ?? []);
/** 已经换过去、却没有能用的 Key：写明哪几样停了 */
const stopped = computed(() => {
  if (keys.value.some(key => key.is_active)) return '';
  const names = [
    settings.value?.write_provider === 'deepseek' ? '写信、检查、翻译' : '',
    settings.value?.search_provider === 'deepseek' ? '上网搜' : ''
  ];
  return names.filter(Boolean).join('和');
});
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
        v-if="stopped"
        type="warning"
        show-icon
        :closable="false"
        :title="`DeepSeek 没有可用的 Key，获客${stopped}现在都用不了。请添加或启用一个，或者换回 OpenAI。`"
      />
      <TestResult v-if="shownResult" :result="shownResult" />
      <ElForm label-position="top" class="max-w-760px" :disabled="!canEdit" @submit.prevent>
        <ElFormItem label="写信、检查、翻译、看回信、核验官网">
          <ElRadioGroup v-model="form.write_provider" aria-label="写信用哪家">
            <ElRadio value="openai">OpenAI</ElRadio>
            <ElRadio value="deepseek">DeepSeek</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
        <template v-if="writing">
          <ElFormItem label="型号（价格为每百万 tokens，高峰价，其他时候半价）">
            <ModelCards v-model="form.write_model" :models="models" exact :disabled="!canEdit" />
          </ElFormItem>
          <ElFormItem label="思考强度（越高越慢、越贵；试用时用的是 Flash、低）">
            <ElRadioGroup v-model="form.write_effort" aria-label="写信的思考强度">
              <ElRadioButton v-for="value in page?.deepseek_efforts" :key="value" :value="value">
                {{ reasoningLabel(value) }}
              </ElRadioButton>
            </ElRadioGroup>
          </ElFormItem>
        </template>
        <ElFormItem label="上网搜：找客户、背调、找联系人、智能体上网查">
          <ElRadioGroup v-model="form.search_provider" aria-label="上网搜用哪家">
            <ElRadio value="openai">OpenAI</ElRadio>
            <ElRadio value="deepseek">DeepSeek</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
      </ElForm>
      <template v-if="writing || searching">
        <ul class="list-disc pl-16px leading-24px">
          <li v-if="writing">AI 写的回信、超级开发信和译文，试用时出过错，页面上会提醒业务员仔细看</li>
          <li v-if="searching">上网搜只有 DeepSeek Flash 能做，搜索不另收钱，只算用量</li>
          <li v-else>上网搜还是用 OpenAI 的 Key，没余额就用不了</li>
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
