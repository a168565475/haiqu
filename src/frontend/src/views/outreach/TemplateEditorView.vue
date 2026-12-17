<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, Refresh } from '@element-plus/icons-vue'

import {
  copyTemplateSet, deleteTemplateLetter, fetchTemplateOptions, fetchTemplateSet, outreachErrorMessage,
  saveTemplateLetter, templateSetAction, translateTemplateLetter, updateTemplateSet,
} from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { LetterVariantCode, TemplateIssue, TemplateLetter, TemplatePlaceholder, TemplateSetDetail } from '@/types/outreach'
import {
  formatDayOffsets, languageLabel, languageNames, parseDayOffsets, templateStatusLabel, templateStatusType, variantLabel,
} from './templateDisplay'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_templateset'))
const canChange = computed(() => authStore.hasPermission('outreach.change_templateset'))
const canApprove = computed(() => authStore.hasPermission('outreach.approve_templateset'))
const canCopy = computed(() => authStore.hasPermission('outreach.add_templateset'))

const id = computed(() => String(route.params.id))
const loading = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const detail = ref<TemplateSetDetail | null>(null)
const etag = ref<string | null>(null)
const placeholders = ref<TemplatePlaceholder[]>([])

const step = ref(1)
const language = ref('en')
const variant = ref<LetterVariantCode>('STANDARD')
const editor = reactive({ subject: '', body: '', emphasis: '' })
const emphasisLines = (text: string) => text.split('\n').map(line => line.trim()).filter(Boolean)
const settingsForm = reactive({ name: '', days: '', notes: '' })
const showPreview = ref(false)
const bodyInput = ref<{ textarea?: HTMLTextAreaElement } | null>(null)
const subjectInput = ref<{ input?: HTMLInputElement } | null>(null)
const lastFocus = ref<'subject' | 'body'>('body')
const newLanguage = ref('')
const saveError = ref('')

const editable = computed(() => !!detail.value && !detail.value.approved_at && canChange.value)
const TRANSLATABLE = ['de', 'fr', 'es', 'it', 'pt', 'nl', 'pl', 'ru', 'ja']
const translating = ref('')
const englishLetter = computed<TemplateLetter | undefined>(() => detail.value?.letters.find(letter =>
  letter.step_number === step.value && letter.language_code === 'en' && letter.variant === variant.value)
  || detail.value?.letters.find(letter => letter.step_number === step.value && letter.language_code === 'en' && letter.variant === 'STANDARD'))
const steps = computed(() => detail.value?.day_offsets.map((day, index) => ({ number: index + 1, day })) || [])
const languages = computed(() => {
  const codes = new Set(['en', ...(detail.value?.letters.map(letter => letter.language_code) || [])])
  if (language.value) codes.add(language.value)
  return [...codes].sort((a, b) => (a === 'en' ? -1 : b === 'en' ? 1 : a.localeCompare(b)))
})
const currentLetter = computed<TemplateLetter | undefined>(() => detail.value?.letters.find(letter =>
  letter.step_number === step.value && letter.language_code === language.value && letter.variant === variant.value))
const dirty = computed(() => editor.subject !== (currentLetter.value?.subject ?? '') || editor.body !== (currentLetter.value?.body ?? '')
  || emphasisLines(editor.emphasis).join('\n') !== (currentLetter.value?.emphasis ?? []).join('\n'))
const errors = computed(() => detail.value?.issues.filter(issue => issue.level === 'error') || [])
const warnings = computed(() => detail.value?.issues.filter(issue => issue.level === 'warning') || [])
const currentIssues = computed(() => detail.value?.issues.filter(issue =>
  issue.step_number === step.value && issue.language_code === language.value && issue.variant === variant.value) || [])
const addableLanguages = computed(() => Object.keys(languageNames).filter(code => !languages.value.includes(code)))

function hasLetter(stepNumber: number, lang: string, kind: LetterVariantCode) {
  return !!detail.value?.letters.some(l => l.step_number === stepNumber && l.language_code === lang && l.variant === kind)
}

function stepErrorCount(stepNumber: number) {
  return errors.value.filter(issue => issue.step_number === stepNumber).length
}

function issueWhere(issue: TemplateIssue) {
  if (!issue.step_number) return '整套'
  return `第 ${issue.step_number} 封 · ${languageLabel(issue.language_code)} · ${variantLabel[issue.variant as LetterVariantCode] || issue.variant}`
}

function resetEditor() {
  saveError.value = ''
  editor.subject = currentLetter.value?.subject ?? ''
  editor.body = currentLetter.value?.body ?? ''
  editor.emphasis = (currentLetter.value?.emphasis ?? []).join('\n')
}

function apply(result: { data: TemplateSetDetail; etag: string | null }, keepEditor = false) {
  detail.value = result.data
  etag.value = result.etag
  settingsForm.name = result.data.name
  settingsForm.days = result.data.day_offsets.join(', ')
  settingsForm.notes = result.data.notes
  if (step.value > result.data.day_offsets.length) step.value = 1
  if (!keepEditor) resetEditor()
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [result, options] = await Promise.all([fetchTemplateSet(id.value), placeholders.value.length ? null : fetchTemplateOptions()])
    if (options) placeholders.value = options.placeholders
    apply(result)
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

async function confirmDiscard() {
  if (!dirty.value || !editable.value) return true
  try {
    await ElMessageBox.confirm('这封信有没保存的修改，确定放弃吗？', '放弃修改', { type: 'warning', confirmButtonText: '放弃', cancelButtonText: '继续编辑' })
    return true
  } catch {
    return false
  }
}

async function select(target: { step?: number; language?: string; variant?: LetterVariantCode }) {
  if (!(await confirmDiscard())) return
  if (target.step !== undefined) step.value = target.step
  if (target.language !== undefined) language.value = target.language
  if (target.variant !== undefined) variant.value = target.variant
  resetEditor()
}

async function addLanguage(code: string) {
  newLanguage.value = ''
  if (code) await select({ language: code, variant: 'STANDARD' })
}

function insertPlaceholder(name: string) {
  const token = `{{${name}}}`
  const field = ['custom_paragraph', 'review_paragraph'].includes(name) ? 'body' : lastFocus.value
  const element = field === 'body' ? bodyInput.value?.textarea : subjectInput.value?.input
  const text = editor[field]
  const start = element?.selectionStart ?? text.length
  const end = element?.selectionEnd ?? text.length
  editor[field] = text.slice(0, start) + token + text.slice(end)
  requestAnimationFrame(() => {
    element?.focus()
    element?.setSelectionRange(start + token.length, start + token.length)
  })
}

const preview = computed(() => {
  const examples = Object.fromEntries(placeholders.value.map(p => [p.name, p.example]))
  const fill = (text: string) => text.replace(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g, (match, name: string) => examples[name] ?? match)
  return { subject: fill(editor.subject), body: fill(editor.body) }
})

async function run<T>(task: () => Promise<T>, success: string) {
  busy.value = true
  try {
    const result = await task()
    if (success) ElMessage.success(success)
    return result
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    return undefined
  } finally {
    busy.value = false
  }
}

async function saveLetter() {
  if (!etag.value) return
  if (!editor.subject.trim() || !editor.body.trim()) { ElMessage.warning('标题和正文都要填'); return }
  saveError.value = ''
  busy.value = true
  try {
    apply(await saveTemplateLetter(id.value, {
      step_number: step.value, language_code: language.value, variant: variant.value, subject: editor.subject, body: editor.body,
      emphasis: emphasisLines(editor.emphasis),
    }, etag.value!))
    ElMessage.success('已保存这封')
  } catch (error) {
    saveError.value = outreachErrorMessage(error)
  } finally {
    busy.value = false
  }
}

async function translateAll() {
  const sources = (detail.value?.letters || []).filter(letter => letter.language_code === 'en')
    .sort((a, b) => a.step_number - b.step_number || a.variant.localeCompare(b.variant))
  if (!sources.length || !etag.value) return
  const target = language.value
  const existing = detail.value!.letters.some(letter => letter.language_code === target)
  try {
    await ElMessageBox.confirm(
      `把英文的 ${sources.length} 封用 AI 翻成${languageLabel(target)}？${existing ? `已有的${languageNames[target] || target}信会被覆盖。` : ''}`,
      'AI 翻译', { type: 'warning', confirmButtonText: '翻译', cancelButtonText: '取消' })
  } catch {
    return
  }
  saveError.value = ''
  busy.value = true
  let done = 0
  const failed: string[] = []
  for (const source of sources) {
    translating.value = `${done + 1}/${sources.length}`
    try {
      apply(await translateTemplateLetter(id.value, { language: target, step_number: source.step_number, variant: source.variant }, etag.value!), true)
    } catch (error) {
      failed.push(`第 ${source.step_number} 封${variantLabel[source.variant as LetterVariantCode]}：${outreachErrorMessage(error)}`)
    }
    done += 1
  }
  translating.value = ''
  busy.value = false
  resetEditor()
  if (failed.length) saveError.value = failed.join('；')
  else ElMessage.success(`已翻译 ${sources.length} 封`)
}

async function removeLetter() {
  if (!etag.value || !currentLetter.value) return
  try {
    await ElMessageBox.confirm(`删除第 ${step.value} 封的${languageLabel(language.value)}${variantLabel[variant.value]}？`, '删除这封', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  const result = await run(() => deleteTemplateLetter(id.value, currentLetter.value!.id, etag.value!), '已删除')
  if (result) apply(result)
}

async function saveSettings() {
  if (!etag.value) return
  const days = parseDayOffsets(settingsForm.days)
  if (!days) { ElMessage.warning('发送日请填整数天，用逗号隔开，例如 0, 3, 8'); return }
  const result = await run(() => updateTemplateSet(id.value, { name: settingsForm.name, day_offsets: days, notes: settingsForm.notes }, etag.value!), '已保存')
  if (result) apply(result, true)
}

async function act(action: 'approve' | 'activate' | 'deactivate') {
  if (!etag.value || !detail.value) return
  const messages = {
    approve: ['审定后这套模板就锁定，不能再改（要改只能复制为新版本）。确定审定吗？', '审定模板', '已审定'],
    activate: ['启用后，之后新生成的开发信都用这套模板；原来启用的那套会自动停用。确定启用吗？', '启用模板', '已启用'],
    deactivate: ['停用后将没有可用的模板，生成开发信会失败。确定停用吗？', '停用模板', '已停用'],
  }[action]
  if (action === 'approve' && dirty.value) { ElMessage.warning('当前这封还有没保存的修改'); return }
  try {
    await ElMessageBox.confirm(messages[0], messages[1], { type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消' })
  } catch {
    return
  }
  const result = await run(() => templateSetAction(id.value, action, etag.value!), messages[2])
  if (result) apply(result)
}

async function copy() {
  let version = ''
  try {
    const answer = await ElMessageBox.prompt('新版本号（如 v20261210）', '复制为新版本', {
      confirmButtonText: '复制', cancelButtonText: '取消', inputValidator: value => !!value?.trim() || '请填写版本号',
    })
    version = answer.value.trim()
  } catch {
    return
  }
  const result = await run(() => copyTemplateSet(id.value, version), '已复制，可以开始修改')
  if (result) await router.push({ name: 'outreach-template-editor', params: { id: result.data.id } }).then(load)
}

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page template-editor erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看开发信模板" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div class="title">
            <el-button link :icon="ArrowLeft" @click="router.push({ name: 'outreach-templates' })">模板列表</el-button>
            <h1>{{ detail?.name || '开发信模板' }}</h1>
            <p v-if="detail">
              版本 {{ detail.version }}
              <el-tag :type="templateStatusType[detail.status]" size="small" effect="light">{{ templateStatusLabel[detail.status] }}</el-tag>
              <el-tag v-if="detail.is_sample" size="small" type="warning" effect="plain">示例，不能用于正式发信</el-tag>
              <span v-if="detail.approved_at">· {{ detail.approved_by_name || '系统' }} 于 {{ new Date(detail.approved_at).toLocaleString() }} 审定</span>
            </p>
          </div>
          <div class="actions">
            <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
            <el-button v-if="detail && canCopy" :disabled="busy" @click="copy">复制为新版本</el-button>
            <el-button v-if="detail && !detail.approved_at && canApprove" type="primary" :disabled="busy || errors.length > 0"
              :title="errors.length ? '还有问题没解决' : ''" @click="act('approve')">审定</el-button>
            <el-button v-if="detail?.status === 'APPROVED' && canApprove" type="primary" :disabled="busy" @click="act('activate')">启用</el-button>
            <el-button v-if="detail?.status === 'ACTIVE' && canApprove" :disabled="busy" @click="act('deactivate')">停用</el-button>
          </div>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <div v-if="detail" v-loading="loading" class="editor-grid">
        <aside class="erp-list-data panel steps">
          <h2>{{ detail.day_offsets.length }} 封信</h2>
          <button v-for="item in steps" :key="item.number" type="button" class="step" :class="{ active: item.number === step }" @click="select({ step: item.number })">
            <strong>第 {{ item.number }} 封</strong><span>第 {{ item.day }} 天发</span>
            <em v-if="stepErrorCount(item.number)" class="bad">{{ stepErrorCount(item.number) }} 个问题</em>
            <em v-else class="good">完整</em>
          </button>

          <el-form v-if="editable" label-position="top" class="settings" @submit.prevent>
            <el-form-item label="名称"><el-input v-model="settingsForm.name" maxlength="150" /></el-form-item>
            <el-form-item label="发送日（逗号隔开）"><el-input v-model="settingsForm.days" /></el-form-item>
            <el-form-item label="备注"><el-input v-model="settingsForm.notes" type="textarea" :rows="2" /></el-form-item>
            <el-button size="small" :disabled="busy" @click="saveSettings">保存设置</el-button>
          </el-form>
          <p v-else class="hint">发送日：{{ formatDayOffsets(detail.day_offsets) }}<br>{{ detail.notes }}</p>
        </aside>

        <section class="erp-list-data panel letter">
          <div class="letter-bar">
            <el-radio-group :model-value="language" size="small" @change="(value: string | number | boolean | undefined) => select({ language: String(value) })">
              <el-radio-button v-for="code in languages" :key="code" :value="code">{{ languageLabel(code) }}</el-radio-button>
            </el-radio-group>
            <el-select v-if="editable" v-model="newLanguage" size="small" placeholder="+ 添加语言" filterable class="add-language" @change="addLanguage">
              <el-option v-for="code in addableLanguages" :key="code" :label="languageLabel(code)" :value="code" />
            </el-select>
            <el-button v-if="editable && TRANSLATABLE.includes(language)" size="small" type="primary" plain :loading="!!translating"
                       :disabled="busy && !translating" @click="translateAll">{{ translating ? `翻译中 ${translating}` : 'AI 翻译' }}</el-button>
          </div>
          <div class="letter-bar">
            <el-radio-group :model-value="variant" @change="(value: string | number | boolean | undefined) => select({ variant: value as LetterVariantCode })">
              <el-radio value="STANDARD">标准版<span class="mark">{{ hasLetter(step, language, 'STANDARD') ? '' : '（未写）' }}</span></el-radio>
              <el-radio value="EXPLORATORY">询问版<span class="mark">{{ hasLetter(step, language, 'EXPLORATORY') ? '' : '（未写）' }}</span></el-radio>
            </el-radio-group>
          </div>

          <div class="letter-grid" :class="{ 'with-original': language !== 'en' && englishLetter }">
          <el-form label-position="top" @submit.prevent>
            <el-form-item label="标题">
              <el-input ref="subjectInput" v-model="editor.subject" :disabled="!editable" maxlength="250" @focus="lastFocus = 'subject'" />
            </el-form-item>
            <el-form-item label="正文">
              <el-input ref="bodyInput" v-model="editor.body" :disabled="!editable" type="textarea" :autosize="{ minRows: 12, maxRows: 26 }"
                class="body-input" @focus="lastFocus = 'body'" />
            </el-form-item>
            <el-form-item label="重点句（选填）">
              <el-input v-model="editor.emphasis" :disabled="!editable" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }"
                placeholder="每行一句，从正文里复制，要一字不差；最多 6 句。审核页面会把这些句子标黄，提醒审核人重点看" />
            </el-form-item>
          </el-form>
          <aside v-if="language !== 'en' && englishLetter" class="original">
            <h4>英文原文</h4>
            <p class="original-subject">{{ englishLetter.subject }}</p>
            <pre>{{ englishLetter.body }}</pre>
          </aside>
          </div>

          <div v-if="editable" class="chips">
            <span class="hint">插入：</span>
            <el-tooltip v-for="item in placeholders" :key="item.name" :content="`${item.label}，例：${item.example}`" placement="top">
              <el-tag class="chip" :type="item.filled_by === 'ai' ? 'primary' : 'info'" effect="plain"
                :class="{ forbidden: variant === 'EXPLORATORY' && item.evidence_required }" @click="insertPlaceholder(item.name)">
                {{ item.label.split('（')[0] }}
              </el-tag>
            </el-tooltip>
          </div>

          <el-alert v-if="saveError" :title="`没保存：${saveError}`" type="error" show-icon :closable="false" class="save-error" />
          <ul v-if="currentIssues.length" class="issues">
            <li v-for="(issue, index) in currentIssues" :key="index" :class="issue.level">{{ issue.message }}</li>
          </ul>

          <div class="letter-actions">
            <el-switch v-model="showPreview" active-text="用示例值预览" />
            <span class="spacer" />
            <template v-if="editable">
              <el-button v-if="currentLetter" :disabled="busy" @click="removeLetter">删除这封</el-button>
              <el-button v-if="dirty" :disabled="busy" @click="resetEditor">撤销修改</el-button>
              <el-button type="primary" :loading="busy" :disabled="!dirty" @click="saveLetter">保存这封</el-button>
            </template>
            <span v-else class="hint">已审定</span>
          </div>

          <div v-if="showPreview" class="preview">
            <p class="preview-subject">{{ preview.subject || '（无标题）' }}</p>
            <pre>{{ preview.body }}</pre>
          </div>
        </section>
      </div>

      <section v-if="detail" class="erp-list-data panel all-issues">
        <h2>检查结果 <span v-if="!errors.length && !warnings.length" class="good">没有问题，可以审定</span></h2>
        <ul class="issues">
          <li v-for="(issue, index) in [...errors, ...warnings]" :key="index" :class="issue.level">
            <button v-if="issue.step_number" type="button" class="where" @click="select({ step: issue.step_number!, language: issue.language_code, variant: issue.variant as LetterVariantCode })">{{ issueWhere(issue) }}</button>
            <span v-else class="where">{{ issueWhere(issue) }}</span>
            {{ issue.message }}
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.template-editor.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; align-items: flex-start; }
  .title h1 { margin: 4px 0 2px; }
  .title p { display: flex; align-items: center; gap: 6px; margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  .editor-grid { display: grid; flex: none; grid-template-columns: 220px minmax(0, 1fr); gap: 14px; }
  .panel h2 { margin: 0 0 12px; font-size: 15px; color: var(--el-text-color-primary); }
  .steps { display: flex; flex-direction: column; gap: 6px; }
  .step {
    display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; padding: 8px 10px; border: 1px solid transparent; border-radius: 8px;
    background: transparent; color: var(--el-text-color-primary); font: inherit; text-align: left; cursor: pointer;
    span { grid-column: 1; font-size: 12px; color: var(--erp-color-text-secondary); }
    em { grid-row: 1 / span 2; grid-column: 2; align-self: center; font-size: 12px; font-style: normal; }
    &:hover { background: var(--el-fill-color-light); }
    &.active { border-color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
  }
  .bad { color: var(--el-color-danger); }
  .good { color: var(--el-color-success); font-size: 12px; font-weight: normal; }
  .settings { margin-top: 12px; }
  .hint { font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
  .letter-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 10px; }
  .letter-grid.with-original { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
  .original { padding: 10px 14px; border: 1px dashed var(--erp-color-border); border-radius: var(--erp-radius-control); background: var(--erp-color-subtle); }
  .original h4 { margin: 0 0 8px; color: var(--erp-color-text-secondary); font-size: 12px; }
  .original-subject { margin: 0 0 8px; font-weight: 600; font-size: 13px; }
  .original pre { margin: 0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; line-height: 20px; white-space: pre-wrap; }
  .add-language { width: 140px; }
  .mark { color: var(--el-color-danger); }
  .body-input :deep(textarea) { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; line-height: 20px; }
  .chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 10px; }
  .chip { cursor: pointer; }
  .chip.forbidden { opacity: .45; text-decoration: line-through; }
  .issues { margin: 0 0 10px; padding: 0; list-style: none; font-size: 13px; line-height: 22px; }
  .issues li.error { color: var(--el-color-danger); }
  .issues li.warning { color: var(--el-color-warning-dark-2); }
  .where { margin-right: 6px; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 600; cursor: pointer; text-decoration: underline; }
  span.where { text-decoration: none; cursor: default; }
  .save-error { margin-bottom: 10px; }
  .letter-actions { display: flex; align-items: center; gap: 8px; }
  .spacer { flex: 1; }
  .preview { margin-top: 12px; padding: 12px 14px; border-radius: 8px; background: var(--el-fill-color-light); color: var(--el-text-color-primary); }
  .preview-subject { margin: 0 0 8px; font-weight: 600; }
  .preview pre { margin: 0; padding: 0; border: 0; background: none; color: inherit; white-space: pre-wrap; word-break: break-word; font: inherit; font-size: 13px; line-height: 20px; }
  .all-issues { flex: none; }
  @media (max-width: 1000px) { .editor-grid { grid-template-columns: 1fr; } }
}
</style>
