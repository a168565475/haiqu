<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh } from '@element-plus/icons-vue'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import {
  createAiKey, deleteAiKey, fetchAiSettings, outreachErrorMessage, testAiConnection, updateAiKey, updateAiSettings,
} from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { AiConnectionTest, AiKey, AiKeyInput, AiSettingsPage, LlmProvider } from '@/types/outreach'

const DEFAULT_BASE_URL = 'https://api.openai.com/v1'
const REASONING_LABELS: Record<string, string> = { '': '默认', low: '低', medium: '中', high: '高', xhigh: '很高', max: '最高' }
const KEY_ERRORS: Record<string, string> = {
  QUOTA_EXCEEDED: '额度用完', AUTH_FAILED: 'Key 无效或被停用', KEY_DECRYPT_FAILED: '无法解密，请重填',
  MODEL_NOT_FOUND: '型号不可用', CONNECTION_FAILED: '连不上 OpenAI',
}

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('ai_gateway.view_aisettings'))
const canEdit = computed(() => authStore.hasPermission('ai_gateway.change_aisettings'))

const loading = ref(false)
const saving = ref(false)
const testing = ref('')
const keyBusy = ref('')
const errorMessage = ref('')
const page = ref<AiSettingsPage | null>(null)
const etag = ref<string | null>(null)
const testResult = ref<AiConnectionTest | null>(null)
const form = reactive({
  provider: 'openai' as LlmProvider, openai_model: '', openai_base_url: '', reasoning_effort: '',
  classify_replies: false,
  grading_rules: '',
})

const keyDialog = reactive({ visible: false, mode: 'add' as 'add' | 'replace' | 'balance', key: null as AiKey | null, name: '', apiKey: '', balance: undefined as number | undefined, saving: false })

const settings = computed(() => page.value?.settings)
const keys = computed(() => page.value?.keys || [])
const firstActiveId = computed(() => keys.value.find(key => key.is_active)?.id)
const modelOptions = computed(() => page.value?.models || [])
const reasoningOptions = computed(() => ['', ...(page.value?.reasoning_choices || [])])

function money(value: number | null | undefined, digits = 2) {
  return value === null || value === undefined ? '—' : `$${Number(value).toFixed(digits)}`
}

function tokens(value: number) {
  return value >= 1_000_000 ? `${(value / 1_000_000).toFixed(2)}M` : value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : String(value)
}

function dateTime(value: string | null) {
  return value ? new Date(value).toLocaleString() : '—'
}

function apply(result: { data: AiSettingsPage; etag: string | null }) {
  page.value = result.data
  etag.value = result.etag
  const current = result.data.settings
  form.provider = current.provider === 'fake' ? 'fake' : 'openai'
  form.openai_model = current.openai_model
  form.openai_base_url = current.openai_base_url === DEFAULT_BASE_URL ? '' : current.openai_base_url
  form.reasoning_effort = current.reasoning_effort
  form.classify_replies = current.classify_replies
  form.grading_rules = current.grading_rules || current.default_grading_rules
}

function storedRules() {
  const text = form.grading_rules.trim()
  return text === settings.value?.default_grading_rules.trim() ? '' : text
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

function settingsDirty() {
  const current = settings.value
  if (!current) return false
  return form.provider !== (current.provider === 'fake' ? 'fake' : 'openai')
    || form.openai_model.trim() !== current.openai_model
    || (form.openai_base_url.trim() || DEFAULT_BASE_URL) !== (current.openai_base_url || DEFAULT_BASE_URL)
    || form.reasoning_effort !== current.reasoning_effort
    || form.classify_replies !== current.classify_replies
    || storedRules() !== current.grading_rules
}

async function save(silent = false) {
  if (!etag.value) return false
  saving.value = true
  try {
    apply(await updateAiSettings({
      provider: form.provider,
      openai_model: form.openai_model.trim(),
      openai_base_url: form.openai_base_url.trim(),
      reasoning_effort: form.reasoning_effort,
      classify_replies: form.classify_replies,
      grading_rules: storedRules(),
    }, etag.value))
    if (!silent) ElMessage.success('已保存，立即生效')
    return true
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    return false
  } finally {
    saving.value = false
  }
}

async function runTest(key?: AiKey) {
  if (settingsDirty() && !(await save(true))) return
  testing.value = key?.id || 'all'
  testResult.value = null
  try {
    const result = await testAiConnection(key?.id)
    testResult.value = result
    await load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    testing.value = ''
  }
}

async function changeKey(key: AiKey, payload: AiKeyInput, success = '已保存') {
  keyBusy.value = key.id
  try {
    apply(await updateAiKey(key.id, payload, key.version))
    ElMessage.success(success)
    return true
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    await load()
    return false
  } finally {
    keyBusy.value = ''
  }
}

async function rename(key: AiKey) {
  try {
    const answer = await ElMessageBox.prompt('给这个 Key 起个名字，方便区分（比如哪个账号、谁充的钱）', '改名', {
      inputValue: key.name, confirmButtonText: '保存', cancelButtonText: '取消', inputValidator: value => !!value?.trim() || '请填写名称',
    })
    await changeKey(key, { name: answer.value.trim() })
  } catch {
    // 取消
  }
}

async function removeKey(key: AiKey) {
  try {
    await ElMessageBox.confirm(`删除「${key.name}」（${key.hint}）？删除后系统不再使用它，已有的用量记录保留。`, '删除 Key', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  keyBusy.value = key.id
  try {
    apply(await deleteAiKey(key.id, key.version))
    ElMessage.success('已删除')
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    keyBusy.value = ''
  }
}

function openKeyDialog(mode: 'add' | 'replace' | 'balance', key: AiKey | null = null) {
  Object.assign(keyDialog, {
    visible: true, mode, key, apiKey: '', saving: false,
    name: mode === 'add' ? `Key ${keys.value.length + 1}` : key?.name || '',
    balance: key?.balance_usd ?? undefined,
  })
}

async function submitKeyDialog() {
  const apiKey = keyDialog.apiKey.trim()
  if (keyDialog.mode !== 'balance' && !apiKey) { ElMessage.warning('请粘贴 API Key'); return }
  keyDialog.saving = true
  try {
    if (keyDialog.mode === 'add') {
      apply(await createAiKey({ name: keyDialog.name.trim() || `Key ${keys.value.length + 1}`, api_key: apiKey }))
      ElMessage.success('已添加。可以点「测试」确认能用')
    } else if (keyDialog.key) {
      const payload: AiKeyInput = keyDialog.mode === 'replace' ? { api_key: apiKey } : { balance_usd: keyDialog.balance ?? null }
      if (!(await changeKey(keyDialog.key, payload, keyDialog.mode === 'replace' ? '已换成新的 Key' : '已记录余额'))) return
    }
    keyDialog.visible = false
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    keyDialog.saving = false
    keyDialog.apiKey = ''
  }
}

const keyDialogTitle = computed(() => ({ add: '添加 API Key', replace: `换 Key：${keyDialog.key?.name}`, balance: `记录余额：${keyDialog.key?.name}` })[keyDialog.mode])

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page ai-settings erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看 AI 模型设置" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>AI 模型设置</h1></div>
          <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <div v-loading="loading" class="settings-grid">
        <section class="erp-list-data panel">
          <h2>模型</h2>
          <el-form label-width="110px" :disabled="!canEdit" @submit.prevent>
            <el-form-item label="模型供应商">
              <el-radio-group v-model="form.provider">
                <el-radio value="openai">OpenAI</el-radio>
                <el-radio value="fake">假模型（只用于测试，不花钱）</el-radio>
              </el-radio-group>
            </el-form-item>
            <template v-if="form.provider === 'openai'">
              <el-form-item label="型号">
                <div class="model-cards" role="radiogroup">
                  <button v-for="item in modelOptions" :key="item.id" type="button" role="radio" :aria-checked="form.openai_model === item.id"
                    :class="['model-card', { on: form.openai_model === item.id }]" :disabled="!canEdit" @click="form.openai_model = item.id">
                    <strong>{{ item.name }}</strong>
                    <span class="model-prices">
                      <span><em>输入</em>${{ Number(item.input_price_per_m) }}</span>
                      <span><em>缓存</em>${{ Number(item.cached_price_per_m).toFixed(2) }}</span>
                      <span><em>输出</em>${{ Number(item.output_price_per_m) }}</span>
                    </span>
                    <small>每百万 tokens</small>
                  </button>
                </div>
              </el-form-item>
              <el-form-item label="推理强度">
                <el-radio-group v-model="form.reasoning_effort">
                  <el-radio-button v-for="value in reasoningOptions" :key="value || 'default'" :value="value">{{ REASONING_LABELS[value] || value }}</el-radio-button>
                </el-radio-group>
              </el-form-item>
              <el-form-item label="接口地址">
                <el-input v-model="form.openai_base_url" :placeholder="`默认 ${DEFAULT_BASE_URL}；走代理或 Azure 时才改`" class="wide" />
              </el-form-item>
            </template>
            <el-form-item label="AI 读客户回信">
              <el-switch v-model="form.classify_replies" />
            </el-form-item>
            <el-form-item label="分级标准">
              <div class="rules-box">
                <el-input v-model="form.grading_rules" type="textarea" :rows="7" maxlength="4000" :disabled="!canEdit" />
                <el-button v-if="canEdit && settings && form.grading_rules.trim() !== settings.default_grading_rules.trim()" link type="primary"
                  @click="form.grading_rules = settings.default_grading_rules">恢复默认</el-button>
              </div>
            </el-form-item>
            <el-form-item v-if="canEdit">
              <el-button type="primary" :loading="saving" :disabled="!!testing" @click="save()">保存</el-button>
              <el-button v-if="form.provider === 'openai'" :loading="testing === 'all'" :disabled="saving || (!!testing && testing !== 'all')" @click="runTest()">保存并测试连接</el-button>
            </el-form-item>
          </el-form>

          <el-alert v-if="testResult" :type="testResult.ok ? 'success' : 'warning'" show-icon :closable="false" class="test-result"
            :title="testResult.ok ? `连接正常（用的是「${testResult.key_name}」）` : testResult.error">
            <template #default>
              <p v-if="testResult.ok">型号 {{ testResult.model }}，耗时 {{ (testResult.latency_ms / 1000).toFixed(1) }} 秒，回答：{{ testResult.reply }}</p>
            </template>
          </el-alert>
          <p v-if="settings?.updated_by_name" class="hint">最后修改：{{ settings.updated_by_name }}，{{ dateTime(settings.updated_at) }}</p>
        </section>

        <section class="erp-list-data panel">
          <h2>用量</h2>
          <div class="usage">
            <div v-for="item in [{ label: '今天', value: page?.usage_today }, { label: '最近 30 天', value: page?.usage_30d }]" :key="item.label">
              <h3>{{ item.label }}</h3>
              <p><span>调用</span><strong>{{ item.value?.calls ?? '—' }}</strong></p>
              <p><span>失败</span><strong>{{ item.value?.failed ?? '—' }}</strong></p>
              <p><span>输入</span><strong>{{ item.value ? tokens(item.value.input_tokens) : '—' }}</strong></p>
              <p><span>输出</span><strong>{{ item.value ? tokens(item.value.output_tokens) : '—' }}</strong></p>
              <p><span>花费</span><strong>{{ money(item.value?.cost_usd, 4) }}</strong></p>
            </div>
          </div>
        </section>
      </div>

      <section v-if="form.provider === 'openai'" class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar">
          <h2>API Key</h2>
          <el-button v-if="canEdit" type="primary" size="small" :icon="Plus" @click="openKeyDialog('add')">添加 Key</el-button>
        </div>
        <div class="erp-list-table-frame">
          <el-table :data="keys" row-key="id" table-layout="fixed" :empty-text="settings?.env_key_available ? '目前用服务器环境变量里的 Key' : '还没有 Key'">
            <el-table-column label="名称" min-width="180">
              <template #default="{ row }">
                <span class="key-name">{{ row.name }}</span>
                <span v-if="row.id === firstActiveId" class="pill pill--on">正在用</span>
              </template>
            </el-table-column>
            <el-table-column label="Key" width="120"><template #default="{ row }"><code class="mono">{{ row.hint }}</code></template></el-table-column>
            <el-table-column label="启用" width="140">
              <template #default="{ row }">
                <div class="state-cell">
                  <el-switch :model-value="row.is_active" :disabled="!canEdit || keyBusy === row.id" size="small"
                    @change="(value: string | number | boolean) => changeKey(row, { is_active: Boolean(value) }, value ? '已启用' : '已停用')" />
                  <el-tooltip v-if="row.last_error_code" :content="`${dateTime(row.last_error_at)} 出错`">
                    <span class="pill pill--bad">{{ KEY_ERRORS[row.last_error_code] || row.last_error_code }}</span>
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="最近使用" width="170"><template #default="{ row }"><span class="num">{{ dateTime(row.last_used_at) }}</span></template></el-table-column>
            <el-table-column label="30 天调用" width="110" align="right"><template #default="{ row }"><span class="num">{{ row.calls_30d }}</span></template></el-table-column>
            <el-table-column label="累计花费" width="120" align="right"><template #default="{ row }"><span class="num">{{ money(row.cost_usd, 2) }}</span></template></el-table-column>
            <el-table-column label="余额" width="150" align="right">
              <template #default="{ row }">
                <el-tooltip v-if="row.balance_usd !== null" :content="`${dateTime(row.balance_recorded_at)} 记录 ${money(row.balance_usd)}，之后花了 ${money(row.spent_since_balance, 2)}`">
                  <strong :class="['num', 'balance', { low: (row.remaining_usd ?? 0) < 5 }]">约 {{ money(row.remaining_usd) }}</strong>
                </el-tooltip>
                <el-button v-else-if="canEdit" link type="primary" @click="openKeyDialog('balance', row)">记录余额</el-button>
                <span v-else>—</span>
              </template>
            </el-table-column>
            <el-table-column v-if="canEdit" label="操作" width="200" align="right" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" :loading="testing === row.id" :disabled="!!testing && testing !== row.id" @click="runTest(row)">测试</el-button>
                <el-button v-if="row.id !== keys[0]?.id" link type="primary" :disabled="keyBusy === row.id" @click="changeKey(row, { make_primary: true }, '已设为首选')">设为首选</el-button>
                <el-dropdown trigger="click" @command="(cmd: string) => cmd === 'rename' ? rename(row) : cmd === 'delete' ? removeKey(row) : openKeyDialog(cmd as 'replace' | 'balance', row)">
                  <el-button link type="primary">更多</el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="balance">记录余额</el-dropdown-item>
                      <el-dropdown-item command="replace">换 Key</el-dropdown-item>
                      <el-dropdown-item command="rename">改名</el-dropdown-item>
                      <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <AppWindowDialog v-model="keyDialog.visible" :title="keyDialogTitle" :width="500">
        <el-form label-width="90px" @submit.prevent>
          <el-form-item v-if="keyDialog.mode === 'add'" label="名称"><el-input v-model="keyDialog.name" maxlength="100" placeholder="如：主账号、备用账号" /></el-form-item>
          <el-form-item v-if="keyDialog.mode !== 'balance'" label="API Key" required>
            <el-input v-model="keyDialog.apiKey" type="password" show-password autocomplete="new-password" placeholder="粘贴 OpenAI 后台的 API Key（sk- 开头）" />
          </el-form-item>
          <el-form-item v-else label="当前余额">
            <div class="price-row"><span>$</span><el-input-number v-model="keyDialog.balance" :min="0" :precision="2" :controls="false" placeholder="0.00" /></div>
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="keyDialog.visible = false">取消</el-button>
          <el-button type="primary" :loading="keyDialog.saving" @click="submitKeyDialog">保存</el-button>
        </template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.ai-settings.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; }
  .settings-grid { display: grid; flex: none; grid-template-columns: 2fr minmax(260px, 1fr); gap: 14px; align-items: start; }
  .panel h2 { margin: 0 0 14px; font-size: 16px; color: var(--el-text-color-primary); }
  .wide { width: 100%; max-width: 460px; }
  .price-row { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .price-row :deep(.el-input-number) { width: 110px; }
  .hint { margin: 4px 0 0; font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
  .test-result { margin-bottom: 10px; }
  .test-result p { margin: 2px 0; color: var(--el-text-color-primary); }
  .usage { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 10px; }
  .usage h3 { margin: 0 0 8px; font-size: 13px; color: var(--el-text-color-primary); }
  .usage p { display: flex; justify-content: space-between; margin: 0 0 6px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .usage strong { font-size: 15px; color: var(--el-text-color-primary); font-variant-numeric: tabular-nums; }
  .table-card { flex: none; }
  .table-toolbar { display: flex; justify-content: space-between; align-items: center; h2 { margin: 0; font-size: 16px; color: var(--el-text-color-primary); } }
  .key-name { margin-right: 8px; font-weight: 600; color: var(--el-text-color-primary); }
  .state-cell { display: flex; align-items: center; gap: 8px; }
  .num { font-variant-numeric: tabular-nums; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: var(--erp-color-text-secondary); }
  .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; line-height: 18px; white-space: nowrap; }
  .pill--on { background: color-mix(in srgb, #2b8a3e 14%, transparent); color: #2b8a3e; }
  .pill--bad { background: color-mix(in srgb, #c92a2a 12%, transparent); color: #c92a2a; }
  .balance { color: var(--el-text-color-primary); }
  .balance.low { color: var(--el-color-danger); }
  .model-cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; width: 100%; max-width: 640px; }
  .model-card {
    display: flex; flex-direction: column; align-items: flex-start; gap: 6px; padding: 12px 14px; border: 1px solid var(--erp-color-border-subtle);
    border-radius: 12px; background: color-mix(in srgb, var(--erp-color-surface, #fff) 70%, transparent); cursor: pointer; text-align: left;
    transition: border-color .15s, box-shadow .15s;
    strong { font-size: 14px; color: var(--el-text-color-primary); }
    small { font-size: 11px; color: var(--erp-color-text-muted); }
    &:hover:not(:disabled) { border-color: var(--erp-color-brand); }
    &.on { border-color: var(--erp-color-brand); box-shadow: 0 0 0 2px color-mix(in srgb, var(--erp-color-brand) 22%, transparent); }
    &:disabled { cursor: default; }
  }
  .model-prices { display: flex; gap: 10px; font-size: 13px; font-variant-numeric: tabular-nums; color: var(--el-text-color-primary);
    em { margin-right: 3px; font-style: normal; font-size: 11px; color: var(--erp-color-text-muted); } }
  @media (max-width: 760px) { .model-cards { grid-template-columns: 1fr; } }
  @media (max-width: 1100px) { .settings-grid { grid-template-columns: 1fr; } }
}
.rules-box { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; width: min(640px, 100%); }
</style>
