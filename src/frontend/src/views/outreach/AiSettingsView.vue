<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { fetchAiSettings, outreachErrorMessage, testAiConnection, updateAiSettings } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { AiConnectionTest, AiSettingsInput, AiSettingsPage, LlmProvider } from '@/types/outreach'

const DEFAULT_BASE_URL = 'https://api.openai.com/v1'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('ai_gateway.view_aisettings'))
const canEdit = computed(() => authStore.hasPermission('ai_gateway.change_aisettings'))

const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const errorMessage = ref('')
const page = ref<AiSettingsPage | null>(null)
const etag = ref<string | null>(null)
const testResult = ref<AiConnectionTest | null>(null)
const availableModels = ref<string[]>([])
const form = reactive({ provider: 'openai' as LlmProvider, api_key: '', openai_model: '', openai_base_url: '' })

const settings = computed(() => page.value?.settings)
const modelOptions = computed(() => {
  const names = new Set(availableModels.value)
  if (form.openai_model) names.add(form.openai_model)
  return [...names].sort()
})
const keyPlaceholder = computed(() => {
  const current = settings.value
  if (current?.api_key_source === 'page') return `已保存（${current.api_key_hint}），留空表示不改`
  if (current?.api_key_source === 'env') return '当前用服务器环境变量里的 Key；在这里填写会优先使用'
  return '粘贴 OpenAI 后台的 API Key（sk- 开头）'
})

function apply(result: { data: AiSettingsPage; etag: string | null }) {
  page.value = result.data
  etag.value = result.etag
  const current = result.data.settings
  form.provider = (current.provider === 'fake' ? 'fake' : 'openai')
  form.openai_model = current.openai_model
  form.openai_base_url = current.openai_base_url === DEFAULT_BASE_URL ? '' : current.openai_base_url
  form.api_key = ''
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    apply(await fetchAiSettings())
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

async function save(extra: AiSettingsInput = {}) {
  if (!etag.value) return false
  const payload: AiSettingsInput = {
    provider: form.provider,
    openai_model: form.openai_model.trim(),
    openai_base_url: form.openai_base_url.trim(),
    ...extra,
  }
  if (form.api_key.trim()) payload.api_key = form.api_key.trim()
  saving.value = true
  try {
    apply(await updateAiSettings(payload, etag.value))
    ElMessage.success('已保存，立即生效')
    return true
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    return false
  } finally {
    saving.value = false
  }
}

async function clearKey() {
  try {
    await ElMessageBox.confirm('清除后会改用服务器环境变量里的 Key（如果有）。确定清除页面上保存的 Key 吗？', '清除 API Key', {
      type: 'warning', confirmButtonText: '清除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  form.api_key = ''
  await save({ clear_api_key: true })
}

async function saveAndTest() {
  // 有没保存的修改就先保存，测试的永远是保存后的配置。
  const dirty = form.api_key.trim() || form.provider !== (settings.value?.provider === 'fake' ? 'fake' : 'openai')
    || form.openai_model.trim() !== settings.value?.openai_model
    || (form.openai_base_url.trim() || DEFAULT_BASE_URL) !== (settings.value?.openai_base_url || DEFAULT_BASE_URL)
  if (dirty && !(await save())) return
  testing.value = true
  testResult.value = null
  try {
    const result = await testAiConnection()
    testResult.value = result
    if (result.models.length) availableModels.value = result.models
    await load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    testing.value = false
  }
}

function formatTokens(value: number) {
  return value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : String(value)
}

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page ai-settings erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看 AI 模型设置" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>AI 模型设置</h1><p>写开发信用的 AI。Key 加密保存、只能改不能看；改完立即生效，不用重启</p></div>
          <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <div v-loading="loading" class="settings-grid">
        <section class="erp-list-data panel">
          <h2>连接</h2>
          <el-form label-width="110px" :disabled="!canEdit" @submit.prevent>
            <el-form-item label="模型供应商">
              <el-radio-group v-model="form.provider">
                <el-radio value="openai">OpenAI</el-radio>
                <el-radio value="fake">假模型（只用于测试，不花钱）</el-radio>
              </el-radio-group>
            </el-form-item>
            <template v-if="form.provider === 'openai'">
              <el-form-item label="API Key">
                <div class="key-row">
                  <el-input v-model="form.api_key" type="password" show-password autocomplete="new-password" :placeholder="keyPlaceholder" class="key-input" />
                  <el-button v-if="settings?.api_key_source === 'page'" @click="clearKey">清除</el-button>
                </div>
                <p class="hint">换 Key 直接粘新的保存即可，旧的会被覆盖。</p>
              </el-form-item>
              <el-form-item label="型号">
                <el-select v-model="form.openai_model" filterable allow-create default-first-option clearable class="model-select"
                  :placeholder="modelOptions.length ? '选择型号' : '先点「保存并测试连接」，会列出你的账号能用的型号'">
                  <el-option v-for="name in modelOptions" :key="name" :label="name" :value="name" />
                </el-select>
              </el-form-item>
              <el-form-item label="接口地址">
                <el-input v-model="form.openai_base_url" :placeholder="`默认 ${DEFAULT_BASE_URL}；走代理或 Azure 时才改`" class="url-input" />
              </el-form-item>
            </template>
            <el-form-item v-if="canEdit">
              <el-button type="primary" :loading="saving" :disabled="testing" @click="save()">保存</el-button>
              <el-button v-if="form.provider === 'openai'" :loading="testing" :disabled="saving" @click="saveAndTest">保存并测试连接</el-button>
            </el-form-item>
          </el-form>

          <el-alert v-if="testResult" :type="testResult.ok ? 'success' : 'warning'" show-icon :closable="false" class="test-result"
            :title="testResult.ok ? '连接正常' : testResult.error">
            <template #default>
              <p v-if="testResult.ok">型号 {{ testResult.model }}，耗时 {{ (testResult.latency_ms / 1000).toFixed(1) }} 秒，回答：{{ testResult.reply }}</p>
              <p v-if="testResult.models.length">账号可用型号 {{ testResult.models.length }} 个，已放进「型号」下拉框。</p>
              <p class="hint">测试只发一句 “Say hello”，不含任何客户资料。</p>
            </template>
          </el-alert>

          <p v-if="settings?.updated_by_name" class="hint">最后修改：{{ settings.updated_by_name }}，{{ settings.updated_at ? new Date(settings.updated_at).toLocaleString() : '' }}</p>
        </section>

        <section class="erp-list-data panel">
          <h2>用量</h2>
          <div class="usage">
            <div v-for="item in [{ label: '今天', value: page?.usage_today }, { label: '最近 30 天', value: page?.usage_30d }]" :key="item.label" class="usage-block">
              <h3>{{ item.label }}</h3>
              <p><span>调用</span><strong>{{ item.value?.calls ?? '—' }}</strong></p>
              <p><span>失败</span><strong>{{ item.value?.failed ?? '—' }}</strong></p>
              <p><span>输入 tokens</span><strong>{{ item.value ? formatTokens(item.value.input_tokens) : '—' }}</strong></p>
              <p><span>输出 tokens</span><strong>{{ item.value ? formatTokens(item.value.output_tokens) : '—' }}</strong></p>
            </div>
          </div>
          <p class="hint">实际花费以 OpenAI 后台账单为准。这里只记次数和 tokens，不保存发给 AI 的内容。</p>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.ai-settings.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; }
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .settings-grid { display: grid; flex: none; grid-template-columns: 2fr minmax(260px, 1fr); gap: 14px; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; }
  .key-row { display: flex; gap: 8px; width: 100%; }
  .key-input, .model-select, .url-input { width: 100%; max-width: 460px; }
  .hint { margin: 4px 0 0; font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
  .test-result { margin-bottom: 10px; }
  .test-result p { margin: 2px 0; color: var(--el-text-color-primary); }
  .usage { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 10px; }
  .usage h3 { margin: 0 0 8px; font-size: 13px; color: var(--el-text-color-primary); }
  .usage p { display: flex; justify-content: space-between; margin: 0 0 6px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .usage strong { font-size: 16px; color: var(--el-text-color-primary); font-variant-numeric: tabular-nums; }
  @media (max-width: 1100px) { .settings-grid { grid-template-columns: 1fr; } }
}
</style>
