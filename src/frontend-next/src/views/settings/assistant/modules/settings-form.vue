<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchAssistantSettings, updateAssistantSettings } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantSettingsPage } from '@/types/assistant';

const page = ref<AssistantSettingsPage | null>(null);
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const form = reactive({
  enabled: false,
  model_name: '',
  reasoning_effort: '',
  raw_files_enabled: false,
  role_notes_enabled: false,
  tools: [] as string[],
  enabled_actions: [] as string[],
  daily_limit_usd: 0,
  monthly_limit_usd: 0
});
const effortLabels: Record<string, string> = { low: '低', medium: '中', high: '高', xhigh: '很高', max: '最高' };
const efforts = computed(() =>
  (page.value?.efforts ?? []).map(value => ({ value, label: effortLabels[value] ?? value }))
);

function fill(data: AssistantSettingsPage) {
  page.value = data;
  Object.assign(form, {
    enabled: data.enabled,
    model_name: data.model_name,
    reasoning_effort: data.reasoning_effort,
    raw_files_enabled: data.raw_files_enabled,
    role_notes_enabled: data.role_notes_enabled,
    tools: data.tools.map(tool => tool.name).filter(name => !data.disabled_tools.includes(name)),
    enabled_actions: [...data.enabled_actions],
    daily_limit_usd: Number(data.daily_limit_usd),
    monthly_limit_usd: Number(data.monthly_limit_usd)
  });
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    fill(await fetchAssistantSettings());
  } catch (reason) {
    error.value = apiErrorMessage(reason, {
      fallback: '设置加载失败。',
      forbidden: '当前账号没有管理企业智能体的权限。'
    });
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (!page.value) return;
  saving.value = true;
  error.value = '';
  const { tools, ...values } = form;
  try {
    fill(
      await updateAssistantSettings({
        ...values,
        daily_limit_usd: String(values.daily_limit_usd ?? 0),
        monthly_limit_usd: String(values.monthly_limit_usd ?? 0),
        disabled_tools: page.value.tools.map(tool => tool.name).filter(name => !tools.includes(name))
      })
    );
    ElMessage.success('已保存');
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '没有保存成功，请再试一次。' });
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div v-loading="loading" class="flex-col gap-12px">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <ElButton v-if="error && !page" class="self-start" @click="load">重试</ElButton>
    <PagePanel v-if="page" title="设置">
      <ElForm label-width="120px" :disabled="saving" @submit.prevent="save">
        <ElFormItem label="启用">
          <ElSwitch v-model="form.enabled" active-text="开启" inactive-text="关闭" />
        </ElFormItem>
        <ElFormItem label="型号">
          <ElSelect v-model="form.model_name" class="w-240px!" aria-label="型号">
            <ElOption v-for="item in page.models" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="推理强度">
          <ElSelect v-model="form.reasoning_effort" class="w-240px!" aria-label="推理强度">
            <ElOption v-for="item in efforts" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="每人每天上限">
          <ElInputNumber
            v-model="form.daily_limit_usd"
            class="w-160px!"
            :min="0"
            :max="1000"
            :precision="2"
            :controls="false"
          />
          <span class="ml-8px">美元</span>
        </ElFormItem>
        <ElFormItem label="全公司每月上限">
          <ElInputNumber
            v-model="form.monthly_limit_usd"
            class="w-160px!"
            :min="0"
            :max="100000"
            :precision="2"
            :controls="false"
          />
          <span class="ml-8px">美元，本月已用 {{ Number(page.month_cost_usd).toFixed(2) }}</span>
        </ElFormItem>
        <ElFormItem label="开放的功能">
          <ElCheckboxGroup v-model="form.tools" class="tool-grid">
            <ElCheckbox v-for="tool in page.tools" :key="tool.name" :value="tool.name" :label="tool.label" />
          </ElCheckboxGroup>
        </ElFormItem>
        <ElFormItem v-if="page.actions.length" label="能办的事">
          <ElCheckboxGroup v-model="form.enabled_actions" class="tool-grid">
            <ElCheckbox
              v-for="item in page.actions"
              :key="item.name"
              :value="item.name"
              :label="item.label"
              :title="item.impact"
            />
          </ElCheckboxGroup>
          <p class="text-secondary">智能体只备好确认卡，本人点“确认”才执行，还要本人在 ERP 里有这个权限。</p>
        </ElFormItem>
        <ElFormItem label="岗位知识">
          <ElCheckbox v-model="form.role_notes_enabled" label="提问时带上本岗位的约定和叫法，内容在“岗位知识”里维护" />
        </ElFormItem>
        <ElFormItem label="PDF 和图片">
          <ElCheckbox
            v-model="form.raw_files_enabled"
            :disabled="!form.tools.includes('read_file')"
            label="允许上传。没法先遮掉客户名，会原样发给模型公司，每次上传要本人同意"
          />
        </ElFormItem>
        <ElFormItem>
          <ElButton type="primary" native-type="submit" :loading="saving">保存</ElButton>
          <span v-if="page.updated_by" class="ml-12px text-secondary">
            {{ page.updated_by }} 改于 {{ formatDateTime(page.updated_at) }}
          </span>
        </ElFormItem>
      </ElForm>
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.tool-grid {
  display: grid;
  width: 100%;
  max-width: 720px;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
}
</style>
