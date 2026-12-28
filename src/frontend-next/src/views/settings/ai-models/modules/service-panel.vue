<script setup lang="ts">
import { computed, ref } from 'vue';
import { QuestionFilled } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import { DEFAULT_BASE_URL } from '../model-display';
import type { AiModelsState } from '../use-ai-models';
import ServiceRow from './service-row.vue';

/** 最上面三行，一行一件事；接口地址、假模型这些平时用不着的收在下面 */
const props = defineProps<{ state: AiModelsState }>();
const { services, modules } = props.state;
const outreach = modules.find(item => item.key === 'outreach');
const assistant = modules.find(item => item.key === 'assistant');

const opened = ref(false);
/** 收起来时，改过的写在外面，免得忘了 */
const rarely = computed(() => {
  const found: string[] = [];
  if (outreach?.state.form.provider === 'fake') found.push('获客正在用假模型');
  if (outreach?.state.form.openai_base_url) found.push('获客的接口地址改过');
  const form = assistant?.state.form;
  if (form?.provider === 'openai') {
    if (form.own_connection === false) found.push('企业智能体沿用获客的连接');
    else if (form.openai_base_url) found.push('企业智能体的接口地址改过');
  }
  return found.join('，');
});
const fake = computed({
  get: () => outreach?.state.form.provider === 'fake',
  set: value => {
    if (outreach) outreach.state.form.provider = value ? 'fake' : 'openai';
  }
});
</script>

<template>
  <PagePanel title="用哪家" flush class="services">
    <div class="head text-12px text-secondary" aria-hidden="true">
      <span>用在哪</span>
      <span>用哪家</span>
      <span class="flex-y-center gap-4px">
        型号
        <ElTooltip content="后面是每百万 tokens 的价格：输入 / 输出。DeepSeek 写的是高峰价，其他时候半价">
          <ElIcon><QuestionFilled /></ElIcon>
        </ElTooltip>
      </span>
      <span class="flex-y-center gap-4px">
        思考强度
        <ElTooltip content="越高越慢、越贵；试用时用的是 DeepSeek Flash、低">
          <ElIcon><QuestionFilled /></ElIcon>
        </ElTooltip>
      </span>
      <span>现在</span>
    </div>
    <ServiceRow v-for="item in services" :key="item.key" :service="item" />
    <div class="border-t-1 border-line border-solid px-16px py-8px">
      <ElButton link type="primary" :aria-expanded="opened" data-testid="rare" @click="opened = !opened">
        {{ opened ? '收起少用的设置' : '少用的设置' }}
      </ElButton>
      <span v-if="rarely && !opened" class="ml-8px text-secondary">{{ rarely }}</span>
      <ElForm v-if="opened" label-position="top" class="rare" @submit.prevent>
        <template v-if="outreach">
          <ElFormItem label="获客的 OpenAI 接口地址（走代理时才改）">
            <ElInput
              v-model="outreach.state.form.openai_base_url"
              :disabled="!outreach.canEdit"
              :placeholder="`默认 ${DEFAULT_BASE_URL}`"
            />
          </ElFormItem>
          <ElFormItem label="获客用假模型（只用于测试，不花钱）">
            <ElSwitch v-model="fake" aria-label="获客用假模型" :disabled="!outreach.canEdit" />
          </ElFormItem>
        </template>
        <template v-if="assistant">
          <ElFormItem label="企业智能体用 OpenAI 时，连接">
            <ElRadioGroup
              v-model="assistant.state.form.own_connection"
              aria-label="连接"
              :disabled="!assistant.canEdit"
            >
              <ElRadio :value="false">沿用获客的</ElRadio>
              <ElRadio :value="true">单独设置</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
          <ElFormItem v-if="assistant.state.form.own_connection" label="企业智能体的 OpenAI 接口地址">
            <ElInput
              v-model="assistant.state.form.openai_base_url"
              :disabled="!assistant.canEdit"
              :placeholder="`默认 ${DEFAULT_BASE_URL}`"
            />
          </ElFormItem>
        </template>
      </ElForm>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.services {
  container: services / inline-size;

  --service-columns: minmax(200px, 1.3fr) 180px minmax(230px, 1.2fr) 112px minmax(112px, 0.6fr);
}

.head {
  display: grid;
  padding: 8px 16px;
  grid-template-columns: minmax(200px, 1.3fr) 180px minmax(230px, 1.2fr) 112px minmax(112px, 0.6fr);
  gap: 16px;
}

.rare {
  display: grid;
  max-width: 860px;
  padding-top: 8px;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 0 24px;
}

@container services (max-width: 940px) {
  .head {
    display: none;
  }
}
</style>
