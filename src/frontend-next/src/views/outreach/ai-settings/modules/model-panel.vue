<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import PagePanel from '@/components/page/page-panel.vue';
import { DEFAULT_BASE_URL, reasoningLabel } from '../ai-display';
import type { AiSettingsState } from '../use-ai-settings';

const props = defineProps<{ state: AiSettingsState }>();
const { page, form, settings, canEdit, saving, testing, testResult, save, runTest } = props.state;

const reasoningOptions = computed(() => ['', ...(page.value?.reasoning_choices ?? [])]);
const rulesChanged = computed(
  () => Boolean(settings.value) && form.grading_rules.trim() !== settings.value?.default_grading_rules.trim()
);

function restoreRules() {
  form.grading_rules = settings.value?.default_grading_rules ?? '';
}
</script>

<template>
  <PagePanel title="模型">
    <template v-if="canEdit" #actions>
      <ElButton
        v-if="form.provider === 'openai'"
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
        :title="testResult.ok ? `连接正常（用的是「${testResult.key_name}」）` : testResult.error"
      >
        <p v-if="testResult.ok">
          型号 {{ testResult.model }}，耗时 {{ (testResult.latency_ms / 1000).toFixed(1) }} 秒，回答：{{
            testResult.reply
          }}
        </p>
      </ElAlert>
      <ElForm label-position="top" class="model-form" :disabled="!canEdit" @submit.prevent>
        <ElFormItem label="模型供应商">
          <ElRadioGroup v-model="form.provider" aria-label="模型供应商">
            <ElRadio value="openai">OpenAI</ElRadio>
            <ElRadio value="fake">假模型（只用于测试，不花钱）</ElRadio>
          </ElRadioGroup>
        </ElFormItem>
        <template v-if="form.provider === 'openai'">
          <ElFormItem label="型号（价格为每百万 tokens）">
            <div class="model-cards" role="radiogroup" aria-label="型号">
              <button
                v-for="item in page?.models"
                :key="item.id"
                type="button"
                role="radio"
                class="model-card"
                :class="{ 'is-on': form.openai_model === item.id }"
                :aria-checked="form.openai_model === item.id"
                :disabled="!canEdit"
                @click="form.openai_model = item.id"
              >
                <strong class="font-600">{{ item.name }}</strong>
                <span class="flex gap-12px text-12px text-secondary">
                  <span>输入 ${{ Number(item.input_price_per_m) }}</span>
                  <span>缓存 ${{ Number(item.cached_price_per_m).toFixed(2) }}</span>
                  <span>输出 ${{ Number(item.output_price_per_m) }}</span>
                </span>
              </button>
            </div>
          </ElFormItem>
          <div class="flex flex-wrap gap-x-24px">
            <ElFormItem label="推理强度">
              <ElRadioGroup v-model="form.reasoning_effort" aria-label="推理强度">
                <ElRadioButton v-for="value in reasoningOptions" :key="value || 'default'" :value="value">
                  {{ reasoningLabel(value) }}
                </ElRadioButton>
              </ElRadioGroup>
            </ElFormItem>
            <ElFormItem label="接口地址（走代理或 Azure 时才改）" class="w-280px">
              <ElInput v-model="form.openai_base_url" :placeholder="`默认 ${DEFAULT_BASE_URL}`" />
            </ElFormItem>
          </div>
        </template>
        <ElFormItem label="AI 读客户回信">
          <ElSwitch v-model="form.classify_replies" aria-label="AI 读客户回信" />
        </ElFormItem>
        <ElFormItem>
          <template #label>
            <span class="inline-flex items-center gap-12px">
              分级标准
              <ElButton v-if="canEdit && rulesChanged" link type="primary" @click="restoreRules">恢复默认</ElButton>
            </span>
          </template>
          <ElInput v-model="form.grading_rules" type="textarea" :rows="8" maxlength="4000" aria-label="分级标准" />
        </ElFormItem>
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
