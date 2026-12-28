<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import type { AiModelOption } from '@/types/outreach';
import PagePanel from '@/components/page/page-panel.vue';
import { DEFAULT_BASE_URL, reasoningLabel } from '../model-display';
import type { ModelSettingsState } from '../use-model-settings';

const props = defineProps<{ state: ModelSettingsState }>();
const { page, form, settings, canEdit, saving, testing, testResult, save, runTest } = props.state;

/** 沿用获客的时，接口不说用的是哪个 Key */
const usedKey = computed(() => (testResult.value?.key_name ? `「${testResult.value.key_name}」` : '获客的 Key'));
/** 只有企业智能体能选沿用获客的还是单独设置 */
const canFollow = computed(() => form.own_connection !== undefined);
const isDeepseek = computed(() => form.provider === 'deepseek');
const models = computed(() => (isDeepseek.value ? page.value?.deepseek_models : page.value?.models) ?? []);
/** 两家的型号各存各的 */
const chosen = computed({
  get: () => (isDeepseek.value ? form.deepseek_model : form.openai_model),
  set: value => {
    if (isDeepseek.value) form.deepseek_model = value;
    else form.openai_model = value;
  }
});
/** DeepSeek 的缓存价不到一分钱，两位小数会写成 0 */
const cachedPrice = (item: AiModelOption) =>
  isDeepseek.value ? Number(item.cached_price_per_m) : Number(item.cached_price_per_m).toFixed(2);

const reasoningOptions = computed(() => [...(canFollow.value ? [] : ['']), ...(page.value?.reasoning_choices ?? [])]);
</script>

<template>
  <PagePanel title="模型">
    <template v-if="canEdit" #actions>
      <ElButton
        v-if="form.provider !== 'fake'"
        :loading="testing === 'all'"
        :disabled="saving || !!testing"
        @click="runTest()"
      >
        保存并测试连接
      </ElButton>
      <ElButton type="primary" data-testid="save-ai" :loading="saving" :disabled="!!testing" @click="save()">
        保存
      </ElButton>
    </template>
    <div class="flex-col gap-12px">
      <ElAlert
        v-if="testResult"
        data-testid="test-result"
        :type="testResult.ok ? 'success' : 'warning'"
        show-icon
        :closable="false"
        :title="testResult.ok ? `连接正常（用的是${usedKey}）` : testResult.error"
      >
        <p v-if="testResult.ok">
          型号 {{ testResult.model }}，耗时 {{ (testResult.latency_ms / 1000).toFixed(1) }} 秒，回答：{{
            testResult.reply
          }}
          <span v-if="testResult.balance" class="ml-12px">账号余额 {{ testResult.balance }}</span>
        </p>
      </ElAlert>
      <ElForm label-position="top" class="model-form" :disabled="!canEdit" @submit.prevent>
        <ElFormItem label="模型供应商">
          <ElRadioGroup v-model="form.provider" aria-label="模型供应商">
            <ElRadio value="openai">OpenAI</ElRadio>
            <ElRadio v-if="canFollow" value="deepseek">DeepSeek</ElRadio>
            <ElRadio v-else value="fake">假模型（只用于测试，不花钱）</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
        <ElFormItem v-if="canFollow && !isDeepseek" label="连接">
          <ElRadioGroup v-model="form.own_connection" aria-label="连接">
            <ElRadio :value="false">沿用获客的</ElRadio>
            <ElRadio :value="true">单独设置</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
        <template v-if="form.provider !== 'fake'">
          <ElFormItem :label="`型号（价格为每百万 tokens${isDeepseek ? '，高峰价，其他时候半价' : ''}）`">
            <div class="model-cards" role="radiogroup" aria-label="型号">
              <button
                v-for="item in models"
                :key="item.id"
                type="button"
                role="radio"
                class="model-card"
                :class="{ 'is-on': chosen === item.id }"
                :aria-checked="chosen === item.id"
                :disabled="!canEdit"
                @click="chosen = item.id"
              >
                <strong class="font-600">{{ item.name }}</strong>
                <span class="flex gap-12px text-12px text-secondary">
                  <span>输入 ${{ Number(item.input_price_per_m) }}</span>
                  <span>缓存 ${{ cachedPrice(item) }}</span>
                  <span>输出 ${{ Number(item.output_price_per_m) }}</span>
                </span>
              </button>
            </div>
          </ElFormItem>
          <ElFormItem v-if="isDeepseek" label="思考强度">
            <ElRadioGroup v-model="form.deepseek_effort" aria-label="思考强度">
              <ElRadioButton v-for="value in page?.deepseek_efforts" :key="value" :value="value">
                {{ reasoningLabel(value) }}
              </ElRadioButton>
            </ElRadioGroup>
          </ElFormItem>
          <div v-else class="flex flex-wrap gap-x-24px">
            <ElFormItem label="推理强度">
              <ElRadioGroup v-model="form.reasoning_effort" aria-label="推理强度">
                <ElRadioButton v-for="value in reasoningOptions" :key="value || 'default'" :value="value">
                  {{ reasoningLabel(value) }}
                </ElRadioButton>
              </ElRadioGroup>
            </ElFormItem>
            <ElFormItem v-if="form.own_connection !== false" label="接口地址（走代理或 Azure 时才改）" class="w-280px">
              <ElInput v-model="form.openai_base_url" :placeholder="`默认 ${DEFAULT_BASE_URL}`" />
            </ElFormItem>
          </div>
        </template>
      </ElForm>
      <p v-if="settings?.updated_by_name" class="text-12px text-secondary">
        最后修改：{{ settings.updated_by_name }}，{{ formatDateTime(settings.updated_at) }}
      </p>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.model-form {
  max-width: 760px;

  :deep(.el-form-item) {
    margin-bottom: 12px;
  }
}

.model-cards {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 8px;
}

.model-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 12px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  color: inherit;
  background: var(--erp-color-surface);
  font: inherit;
  line-height: 20px;
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--erp-color-brand);
  }

  &.is-on {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-selected);
  }

  &:disabled {
    cursor: default;
  }
}
</style>
