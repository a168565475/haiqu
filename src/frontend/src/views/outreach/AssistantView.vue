<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Close, CopyDocument, Document, Plus, Promotion, Search } from '@element-plus/icons-vue'

import {
  askAssistant, fetchAssistantMeta, fetchAssistantMethod, fetchAssistantMethods, fetchAssistantThread, fetchAssistantThreads,
  fetchAssistantWebsites, fetchInboundMail, fetchLeadCompanies, fetchLeadCompany, followUpAssistant, outreachDate, outreachErrorMessage,
  uploadAssistantFile,
} from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type {
  AssistantFileRef, AssistantMessage, AssistantMeta, AssistantMethod, AssistantMethodDetail, AssistantThread, AssistantThreadDetail, LeadCompany,
} from '@/types/outreach'
import { renderMarkdown } from './assistantMarkdown'
import { splitSource } from './assistantSource'

const authStore = useAuthStore()
const route = useRoute()
const router = useRouter()
const canView = computed(() => authStore.hasPermission('outreach.view_assistantthread'))
const canAsk = computed(() => authStore.hasPermission('outreach.add_assistantthread'))

const tab = ref<'ask' | 'methods' | 'websites'>('ask')
const meta = ref<AssistantMeta | null>(null)
const threads = ref<AssistantThread[]>([])
const active = ref<AssistantThreadDetail | null>(null)
const errorMessage = ref('')
const sending = ref(false)
const answerList = ref<HTMLElement | null>(null)
let timer: number | undefined

type PendingFile = AssistantFileRef & { kind: 'pdf' | 'image'; preview: string }
const form = reactive({ scenario: 'research', question: '', attachment: '', company_id: '' as string, use_web: true, showPaste: false, files: [] as PendingFile[] })
const followForm = reactive({ question: '', attachment: '', use_web: false, showPaste: false, files: [] as PendingFile[] })
const PASTE_FIRST = ['deal', 'inquiry', 'negotiation']

// ── 上传文件：PDF 和截图交给 AI 直接看；Word / Excel / 文本转成文字放进资料框 ──
const ATTACHMENT_MAX = 12000
const MAX_FILES = 6
const IMAGE_SUFFIX: Record<string, string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp' }
const fileInput = ref<HTMLInputElement | null>(null)
const uploading = ref<'' | 'ask' | 'follow'>('')
let fileTarget: 'ask' | 'follow' = 'ask'

function chooseFile(target: 'ask' | 'follow') {
  fileTarget = target
  fileInput.value?.click()
}

async function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = Array.from(input.files || [])
  input.value = ''
  await uploadFiles(picked, fileTarget)
}

// 截图直接粘贴（Ctrl / ⌘ + V）
async function onPaste(event: ClipboardEvent, where: 'ask' | 'follow') {
  const images = Array.from(event.clipboardData?.items || [])
    .filter(item => item.kind === 'file' && item.type in IMAGE_SUFFIX)
    .map(item => item.getAsFile())
    .filter((file): file is File => !!file)
  if (!images.length) return
  event.preventDefault()
  const stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '')
  await uploadFiles(images.map((file, index) =>
    new File([file], `截图-${stamp}${images.length > 1 ? `-${index + 1}` : ''}.${IMAGE_SUFFIX[file.type]}`, { type: file.type })), where)
}

async function uploadFiles(picked: File[], where: 'ask' | 'follow') {
  if (!picked.length || uploading.value) return
  const target = where === 'ask' ? form : followForm
  uploading.value = where
  try {
    for (const file of picked) {
      if (file.size > 10 * 1024 * 1024) { ElMessage.warning(`${file.name} 超过 10 MB`); continue }
      const result = await uploadAssistantFile(file)
      if (result.kind === 'text') {
        const before = target.attachment.trim()
        const joined = `${before ? `${before}\n\n` : ''}【${result.filename}】\n${result.text}`
        target.attachment = joined.slice(0, ATTACHMENT_MAX)
        target.showPaste = true
        if (result.truncated || joined.length > ATTACHMENT_MAX) ElMessage.warning(`资料最多 ${ATTACHMENT_MAX} 字，后面的没放进去`)
        continue
      }
      if (target.files.length >= MAX_FILES) { ElMessage.warning(`一次最多 ${MAX_FILES} 个文件`); break }
      target.files.push({ id: result.id, filename: result.filename, size: result.size, kind: result.kind,
                          preview: result.kind === 'image' ? URL.createObjectURL(file) : '' })
    }
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    uploading.value = ''
  }
}

function removeFile(target: { files: PendingFile[] }, id: string) {
  const file = target.files.find(item => item.id === id)
  if (file?.preview) URL.revokeObjectURL(file.preview)
  target.files = target.files.filter(item => item.id !== id)
}

function clearFiles(target: { files: PendingFile[] }) {
  for (const file of target.files) if (file.preview) URL.revokeObjectURL(file.preview)
  target.files = []
}

function fileSize(bytes: number) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`
}
const companyOptions = ref<LeadCompany[]>([])
const companyLoading = ref(false)

const scenarioMap = computed(() => Object.fromEntries((meta.value?.scenarios || []).map(item => [item.id, item])))
const scenario = computed(() => scenarioMap.value[form.scenario])
const activeScenario = computed(() => (active.value ? scenarioMap.value[active.value.scenario] : undefined))
const groupedScenarios = computed(() => (meta.value?.scenario_groups || []).map(group => ({
  group, items: (meta.value?.scenarios || []).filter(item => item.group === group),
})))
const busy = computed(() => (active.value?.messages || []).some(message => ['QUEUED', 'RUNNING'].includes(message.status)))
const pasteFirst = computed(() => PASTE_FIRST.includes(form.scenario))

const LANG: Record<string, string> = {
  en: 'English', de: 'Deutsch', fr: 'Français', es: 'Español', it: 'Italiano', pt: 'Português', nl: 'Nederlands', pl: 'Polski',
  ru: 'Русский', ja: '日本語', zh: '中文', sv: 'Svenska', da: 'Dansk', no: 'Norsk', fi: 'Suomi', cs: 'Čeština',
}

// ── 方法库 ──
const methodGroup = ref('')
const methodQuery = ref('')
const methods = ref<AssistantMethod[]>([])
const methodDetail = ref<AssistantMethodDetail | null>(null)
const methodOpen = ref(false)
const methodLoading = ref(false)
const websites = ref<{ title: string; content: string }[]>([])
const methodHtml = computed(() => (methodDetail.value ? renderMarkdown(methodDetail.value.content) : ''))
const filteredMethods = computed(() => {
  const query = methodQuery.value.trim().toLowerCase()
  return methods.value.filter(row => (!methodGroup.value || row.group === methodGroup.value)
    && (!query || row.title.toLowerCase().includes(query) || row.id.toLowerCase().includes(query)))
})

async function loadThreads() {
  threads.value = await fetchAssistantThreads()
}

async function openThread(id: string, scroll = true) {
  try {
    active.value = await fetchAssistantThread(id)
    tab.value = 'ask'
    followForm.use_web = false
    if (scroll) scrollToEnd()
    schedule()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  }
}

function scrollToEnd() {
  nextTick(() => answerList.value?.scrollTo({ top: answerList.value.scrollHeight, behavior: 'smooth' }))
}

function schedule() {
  window.clearTimeout(timer)
  if (!busy.value || !active.value) return
  const id = active.value.id
  timer = window.setTimeout(async () => {
    if (active.value?.id !== id) return
    const wasBusy = busy.value
    await openThread(id, false)
    if (wasBusy && !busy.value) {
      await loadThreads()
      scrollToEnd()
    }
  }, 3000)
}

function newThread() {
  window.clearTimeout(timer)
  active.value = null
  tab.value = 'ask'
  if (route.query.thread) router.replace({ query: {} })
}

function pickScenario(id: string) {
  form.scenario = id
  form.use_web = !!scenarioMap.value[id]?.web
  form.showPaste = PASTE_FIRST.includes(id)
}

async function searchCompanies(query: string) {
  companyLoading.value = true
  try {
    companyOptions.value = (await fetchLeadCompanies({ q: query, page_size: 20 })).data
  } catch {
    companyOptions.value = []
  } finally {
    companyLoading.value = false
  }
}

async function submit() {
  if (!form.question.trim() && !form.attachment.trim() && !form.company_id && !form.files.length) {
    ElMessage.warning('请写问题、粘贴资料或选一家公司')
    return
  }
  sending.value = true
  try {
    const thread = await askAssistant({
      scenario: form.scenario, question: form.question, attachment: form.attachment, company_id: form.company_id || null,
      use_web: form.use_web && !!scenario.value?.web, file_ids: form.files.map(file => file.id),
    })
    form.question = ''
    form.attachment = ''
    clearFiles(form)
    active.value = thread
    router.replace({ query: { thread: thread.id } })
    await loadThreads()
    schedule()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    sending.value = false
  }
}

async function submitFollowUp() {
  if (!active.value || (!followForm.question.trim() && !followForm.attachment.trim() && !followForm.files.length)) return
  sending.value = true
  try {
    active.value = await followUpAssistant(active.value.id, {
      question: followForm.question, attachment: followForm.attachment, use_web: followForm.use_web,
      file_ids: followForm.files.map(file => file.id),
    })
    followForm.question = ''
    followForm.attachment = ''
    clearFiles(followForm)
    followForm.showPaste = false
    scrollToEnd()
    await loadThreads()
    schedule()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    sending.value = false
  }
}

function retry(message: AssistantMessage) {
  followForm.question = message.question
  followForm.attachment = message.attachment
  followForm.showPaste = !!message.attachment
  followForm.use_web = message.use_web
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.error('复制失败')
  }
}

async function openMethod(id: string) {
  methodOpen.value = true
  methodLoading.value = true
  try {
    methodDetail.value = await fetchAssistantMethod(id)
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    methodOpen.value = false
  } finally {
    methodLoading.value = false
  }
}

function host(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

function elapsed(message: AssistantMessage) {
  const seconds = Math.max(0, Math.round((Date.now() - new Date(message.created_at).getTime()) / 1000))
  return seconds < 60 ? `${seconds} 秒` : `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`
}

const tick = ref(0)
let ticker: number | undefined

watch(tab, async value => {
  if (value === 'methods' && !methods.value.length) methods.value = await fetchAssistantMethods()
  if (value === 'websites' && !websites.value.length) websites.value = await fetchAssistantWebsites()
})

async function applyEntry() {
  // 从线索公司「AI 背调」、收到的邮件「回复建议」跳过来时预填。
  const query = route.query
  if (typeof query.thread === 'string') {
    await openThread(query.thread)
    return
  }
  if (typeof query.scenario === 'string' && scenarioMap.value[query.scenario]) pickScenario(query.scenario)
  if (typeof query.company === 'string') {
    form.company_id = query.company
    try {
      companyOptions.value = [await fetchLeadCompany(query.company)]
    } catch {
      form.company_id = ''
    }
  }
  if (typeof query.inbound === 'string') {
    try {
      const mail = (await fetchInboundMail(query.inbound)).data
      pickScenario('inquiry')
      form.attachment = `From: ${mail.from_name} <${mail.from_address}>\nSubject: ${mail.subject}\n\n${mail.text_body}`.trim()
      form.showPaste = true
      if (mail.company_id) {
        form.company_id = mail.company_id
        companyOptions.value = [{ id: mail.company_id, name: mail.company_name } as LeadCompany]
      }
      form.question = '这封来信怎么回？'
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error))
    }
  }
}

onMounted(async () => {
  if (!canView.value) return
  ticker = window.setInterval(() => { tick.value += 1 }, 1000)
  try {
    meta.value = await fetchAssistantMeta()
    pickScenario(form.scenario)
    await loadThreads()
    await applyEntry()
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  }
})

onBeforeUnmount(() => {
  window.clearTimeout(timer)
  window.clearInterval(ticker)
})
</script>

<template>
  <section class="outreach-page assistant-page">
    <input ref="fileInput" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.xlsx,.xls,.txt,.md,.csv" multiple hidden @change="onFile" />
    <el-empty v-if="!canView" description="当前账号无权使用业务助手" :image-size="72" />
    <template v-else>
      <header class="assistant-top">
        <h1>业务助手</h1>
        <nav class="assistant-tabs" role="tablist">
          <button :class="{ on: tab === 'ask' }" role="tab" @click="tab = 'ask'">问助手</button>
          <button :class="{ on: tab === 'methods' }" role="tab" @click="tab = 'methods'">方法库 <span>{{ meta?.method_total || 129 }}</span></button>
          <button :class="{ on: tab === 'websites' }" role="tab" @click="tab = 'websites'">外贸网址</button>
        </nav>
      </header>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false" />

      <!-- 问助手 -->
      <div v-show="tab === 'ask'" class="assistant-body">
        <aside class="thread-list glass">
          <el-button v-if="canAsk" type="primary" :icon="Plus" class="new-button" @click="newThread">新对话</el-button>
          <div class="thread-scroll">
            <button v-for="thread in threads" :key="thread.id" class="thread-item" :class="{ on: active?.id === thread.id }"
                    @click="router.replace({ query: { thread: thread.id } }); openThread(thread.id)">
              <span class="thread-title">{{ thread.title }}</span>
              <span class="thread-meta">
                <span>{{ scenarioMap[thread.scenario]?.title || thread.scenario }}</span>
                <i v-if="thread.last_status === 'QUEUED' || thread.last_status === 'RUNNING'" class="dot dot--busy" />
                <i v-else-if="thread.last_status === 'FAILED'" class="dot dot--failed" />
              </span>
            </button>
            <el-empty v-if="!threads.length" description="暂无对话" :image-size="48" />
          </div>
        </aside>

        <!-- 新对话 -->
        <main v-if="!active" class="composer">
          <section v-for="block in groupedScenarios" :key="block.group" class="scenario-group">
            <h2>{{ block.group }}</h2>
            <div class="scenario-grid">
              <button v-for="item in block.items" :key="item.id" class="scenario-tile" :class="{ on: form.scenario === item.id }"
                      @click="pickScenario(item.id)">
                <span>{{ item.title }}</span>
                <em v-if="item.web">联网</em>
              </button>
            </div>
          </section>

          <section v-if="canAsk" class="ask-card glass" @paste="onPaste($event, 'ask')">
            <div class="ask-head">
              <strong>{{ scenario?.title }}</strong>
              <el-select v-model="form.company_id" filterable remote clearable :remote-method="searchCompanies" :loading="companyLoading"
                         placeholder="关联客户" class="company-select" @focus="!companyOptions.length && searchCompanies('')">
                <el-option v-for="item in companyOptions" :key="item.id" :label="item.name" :value="item.id">
                  <span>{{ item.name }}</span>
                  <span class="option-meta">{{ [item.country_code, item.grade].filter(Boolean).join(' · ') }}</span>
                </el-option>
              </el-select>
            </div>
            <el-input v-if="form.showPaste || pasteFirst" v-model="form.attachment" type="textarea" :rows="7" maxlength="12000"
                      placeholder="客户来信 / 资料" class="paste-box" />
            <el-input v-model="form.question" type="textarea" :autosize="{ minRows: 3, maxRows: 8 }" maxlength="4000"
                      placeholder="问题" @keydown.ctrl.enter="submit" @keydown.meta.enter="submit" />
            <div class="ask-actions">
              <div class="ask-options">
                <el-button v-if="!pasteFirst" link type="primary" @click="form.showPaste = !form.showPaste">
                  {{ form.showPaste ? '收起资料' : '粘贴资料' }}
                </el-button>
                <el-button link type="primary" :loading="uploading === 'ask'" :disabled="!!uploading" @click="chooseFile('ask')">上传文件</el-button>
                <span v-for="file in form.files" :key="file.id" class="file-chip">
                  <img v-if="file.preview" :src="file.preview" alt="" class="file-thumb" /><el-icon v-else><Document /></el-icon>{{ file.filename }}<small>{{ fileSize(file.size) }}</small>
                  <button type="button" aria-label="移除文件" @click="removeFile(form, file.id)"><el-icon><Close /></el-icon></button></span>
                <el-switch v-if="scenario?.web" v-model="form.use_web" active-text="联网查" />
              </div>
              <el-button type="primary" :icon="Promotion" :loading="sending" @click="submit">提问</el-button>
            </div>
          </section>
        </main>

        <!-- 对话 -->
        <main v-else class="conversation">
          <header class="conversation-head glass">
            <div>
              <h2>{{ active.title }}</h2>
              <div class="conversation-meta">
                <span class="scenario-pill">{{ activeScenario?.title || active.scenario }}</span>
                <router-link v-if="active.company_id" :to="{ name: 'outreach-companies', query: { open: active.company_id } }">
                  {{ active.company_name }}
                </router-link>
                <span>{{ outreachDate(active.created_at) }}</span>
              </div>
            </div>
          </header>

          <div ref="answerList" class="messages">
            <article v-for="message in active.messages" :key="message.id" class="turn">
              <div class="question">
                <p>{{ message.question }}</p>
                <span v-for="file in message.files || []" :key="file.id" class="file-chip file-chip--sent"><el-icon><Document /></el-icon>{{ file.filename }}</span>
                <details v-if="message.attachment" class="question-attachment">
                  <summary>资料 {{ message.attachment.length }} 字</summary>
                  <pre>{{ message.attachment }}</pre>
                </details>
                <span v-if="message.use_web" class="web-mark">联网</span>
              </div>

              <div v-if="message.status === 'QUEUED' || message.status === 'RUNNING'" class="answer glass answer--busy">
                <div class="thinking"><i /><i /><i /></div>
                <span>{{ message.status_label }} · {{ (tick, elapsed(message)) }}</span>
              </div>

              <div v-else-if="message.status === 'FAILED'" class="answer glass answer--failed">
                <el-alert :title="message.error || '没有答完'" type="error" show-icon :closable="false" />
                <el-button v-if="canAsk" size="small" @click="retry(message)">重新提问</el-button>
              </div>

              <div v-else class="answer glass">
                <section class="block block--conclusion">
                  <h3>结论<span v-if="message.result.stage" class="stage-pill">{{ message.result.stage }}</span></h3>
                  <p class="conclusion">{{ message.result.conclusion }}</p>
                </section>

                <section v-if="message.result.evidence?.length" class="block">
                  <h3>依据</h3>
                  <ul class="evidence">
                    <li v-for="(item, index) in message.result.evidence" :key="index">
                      <span>{{ item.point }}</span>
                      <template v-for="(part, partIndex) in splitSource(item.source)" :key="partIndex">
                        <a v-if="part.url" :href="part.url" target="_blank" rel="noopener noreferrer" class="source">{{ part.text }}</a>
                        <span v-else class="source">{{ part.text }}</span>
                      </template>
                    </li>
                  </ul>
                </section>

                <div class="two-col">
                  <section v-if="message.result.next_actions?.length" class="block block--actions">
                    <h3>下一步</h3>
                    <ol>
                      <li v-for="(item, index) in message.result.next_actions" :key="index">{{ item }}</li>
                    </ol>
                  </section>
                  <section v-if="message.result.missing?.length" class="block block--missing">
                    <h3>还缺</h3>
                    <ul>
                      <li v-for="(item, index) in message.result.missing" :key="index">{{ item }}</li>
                    </ul>
                  </section>
                </div>

                <section v-if="message.result.draft" class="block block--draft">
                  <div class="draft-head">
                    <h3>草稿</h3>
                    <span v-if="message.result.draft_language" class="scenario-pill">{{ LANG[message.result.draft_language] || message.result.draft_language }}</span>
                    <el-button size="small" :icon="CopyDocument" @click="copy(message.result.draft || '')">复制</el-button>
                  </div>
                  <pre class="draft">{{ message.result.draft }}</pre>
                </section>

                <section v-if="message.result.explanation" class="block">
                  <h3>中文拆解</h3>
                  <p class="conclusion">{{ message.result.explanation }}</p>
                </section>

                <footer class="refs">
                  <div v-if="message.methods.length" class="ref-row">
                    <span class="ref-label">方法</span>
                    <button v-for="item in message.methods" :key="item.id" class="chip chip--method" @click="openMethod(item.id)">
                      {{ item.id }} {{ item.title }}
                    </button>
                  </div>
                  <div v-if="message.kb_refs.length" class="ref-row">
                    <span class="ref-label">知识库</span>
                    <span v-for="item in message.kb_refs" :key="item.id" class="chip">{{ item.title }}</span>
                  </div>
                  <div v-if="message.sources.length" class="ref-row">
                    <span class="ref-label">网页</span>
                    <a v-for="url in message.sources" :key="url" class="chip chip--link" :href="url" target="_blank" rel="noopener noreferrer">{{ host(url) }}</a>
                  </div>
                </footer>
              </div>
            </article>
          </div>

          <section v-if="canAsk" class="follow glass" @paste="onPaste($event, 'follow')">
            <el-input v-if="followForm.showPaste" v-model="followForm.attachment" type="textarea" :rows="4" maxlength="12000"
                      placeholder="客户来信 / 资料" />
            <el-input v-model="followForm.question" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" maxlength="4000"
                      placeholder="继续问" :disabled="busy" @keydown.ctrl.enter="submitFollowUp" @keydown.meta.enter="submitFollowUp" />
            <div class="ask-actions">
              <div class="ask-options">
                <el-button link type="primary" @click="followForm.showPaste = !followForm.showPaste">
                  {{ followForm.showPaste ? '收起资料' : '粘贴资料' }}
                </el-button>
                <el-button link type="primary" :loading="uploading === 'follow'" :disabled="!!uploading" @click="chooseFile('follow')">上传文件</el-button>
                <span v-for="file in followForm.files" :key="file.id" class="file-chip">
                  <img v-if="file.preview" :src="file.preview" alt="" class="file-thumb" /><el-icon v-else><Document /></el-icon>{{ file.filename }}<small>{{ fileSize(file.size) }}</small>
                  <button type="button" aria-label="移除文件" @click="removeFile(followForm, file.id)"><el-icon><Close /></el-icon></button></span>
                <el-switch v-if="activeScenario?.web" v-model="followForm.use_web" active-text="联网查" />
              </div>
              <el-button type="primary" :icon="Promotion" :loading="sending" :disabled="busy" @click="submitFollowUp">发送</el-button>
            </div>
          </section>
        </main>
      </div>

      <!-- 方法库 -->
      <div v-show="tab === 'methods'" class="methods-body">
        <aside class="group-list glass">
          <button :class="{ on: !methodGroup }" @click="methodGroup = ''">全部 <span>{{ meta?.method_total }}</span></button>
          <button v-for="group in meta?.method_groups || []" :key="group.code" :class="{ on: methodGroup === group.code }" @click="methodGroup = group.code">
            {{ group.name }} <span>{{ group.count }}</span>
          </button>
        </aside>
        <main class="method-main">
          <el-input v-model="methodQuery" :prefix-icon="Search" clearable placeholder="搜索方法" class="method-search" />
          <div class="method-grid">
            <button v-for="row in filteredMethods" :key="row.id" class="method-card glass" @click="openMethod(row.id)">
              <span class="method-id">{{ row.id }}</span>
              <strong>{{ row.title }}</strong>
              <span class="method-group">{{ row.group_name }}</span>
            </button>
          </div>
          <el-empty v-if="methods.length && !filteredMethods.length" description="没有匹配的方法" :image-size="56" />
        </main>
      </div>

      <!-- 外贸网址 -->
      <div v-show="tab === 'websites'" class="websites-body">
        <article v-for="doc in websites" :key="doc.title" class="doc glass">
          <h2>{{ doc.title }}</h2>
          <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown 先转义全部文本 -->
          <div class="markdown" v-html="renderMarkdown(doc.content)" />
        </article>
      </div>

      <el-drawer v-model="methodOpen" size="min(760px, 92vw)" :title="methodDetail ? `${methodDetail.id} ${methodDetail.title}` : ''" destroy-on-close>
        <div v-loading="methodLoading" class="method-drawer">
          <span v-if="methodDetail" class="scenario-pill method-group-pill">{{ methodDetail.group_name }}</span>
          <!-- eslint-disable-next-line vue/no-v-html -- renderMarkdown 先转义全部文本 -->
          <div class="markdown" v-html="methodHtml" />
        </div>
      </el-drawer>
    </template>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/workbench' as workbench;

.assistant-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  height: 100%;
  min-height: 0;
  padding: 4px 2px 12px;
}

.glass { @include workbench.glass-card; transform: none !important; }

.assistant-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  h1 { margin: 0; font-size: 20px; font-family: var(--erp-font-display); }
}

.assistant-tabs {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-pill);
  background: var(--erp-input-surface);
  button {
    height: 30px;
    padding: 0 16px;
    border: 0;
    border-radius: var(--erp-radius-pill);
    background: transparent;
    color: var(--erp-color-text-secondary);
    font: inherit;
    font-size: 13px;
    cursor: pointer;
    transition: background var(--erp-motion-feedback, 160ms), color var(--erp-motion-feedback, 160ms);
    span { margin-left: 2px; font-size: 11px; opacity: 0.7; }
    &.on { background: var(--erp-color-brand); color: var(--erp-color-text-inverse); }
  }
}

.assistant-body, .methods-body {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  gap: 14px;
  flex: 1;
  min-height: 0;
}

.thread-list, .group-list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 12px;
}
.new-button { width: 100%; margin-bottom: 10px; }
.thread-scroll { flex: 1; min-height: 0; overflow: auto; margin: 0 -4px; padding: 0 4px; }
.thread-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  width: 100%;
  padding: 9px 10px;
  border: 0;
  border-radius: var(--erp-radius-control);
  background: transparent;
  color: var(--erp-color-text-primary);
  text-align: left;
  font: inherit;
  cursor: pointer;
  &:hover { background: var(--erp-color-hover); }
  &.on { background: var(--erp-color-selected); }
}
.thread-title { overflow: hidden; font-size: 13px; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.thread-meta { display: flex; align-items: center; gap: 6px; color: var(--erp-color-text-muted); font-size: 11px; }
.dot { width: 7px; height: 7px; border-radius: 50%; }
.dot--busy { background: var(--el-color-primary); animation: pulse 1.2s infinite; }
.dot--failed { background: var(--el-color-danger); }

.composer { display: flex; flex-direction: column; gap: 14px; min-height: 0; overflow: auto; padding-right: 2px; }
.scenario-group h2 { margin: 0 0 8px; color: var(--erp-color-text-secondary); font-size: 12px; font-weight: 600; letter-spacing: 0.04em; }
.scenario-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 8px; }
.scenario-tile {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 44px;
  padding: 10px 14px;
  border: 1px solid var(--erp-color-border);
  border-radius: 12px;
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms, box-shadow 160ms, transform 160ms;
  em { flex: none; padding: 1px 6px; border-radius: 999px; background: color-mix(in srgb, #1971c2 12%, transparent); color: #1971c2; font-size: 10px; font-style: normal; }
  &:hover { border-color: var(--erp-color-brand); transform: translateY(-1px); }
  &.on { border-color: var(--erp-color-brand); box-shadow: 0 0 0 2px color-mix(in srgb, var(--erp-color-brand) 22%, transparent); font-weight: 600; }
}

.ask-card, .follow { display: flex; flex-direction: column; gap: 10px; padding: 16px; }
.ask-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; strong { font-size: 15px; } }
.company-select { width: min(340px, 100%); }
.option-meta { float: right; margin-left: 12px; color: var(--erp-color-text-muted); font-size: 12px; }
.ask-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.ask-options { display: flex; align-items: center; gap: 16px; }

.conversation { display: flex; flex-direction: column; gap: 12px; min-height: 0; }
.scenario-pill { padding: 1px 9px; border-radius: 999px; background: color-mix(in srgb, var(--erp-color-brand) 12%, transparent); color: var(--erp-color-brand); font-size: 12px; }
.conversation-head { padding: 12px 16px; h2 { margin: 0 0 6px; font-size: 16px; } }
.conversation-meta { display: flex; align-items: center; gap: 12px; color: var(--erp-color-text-muted); font-size: 12px; a { color: var(--erp-color-brand); } }
.messages { display: flex; flex: 1; flex-direction: column; gap: 18px; min-height: 0; overflow: auto; padding: 2px 4px 2px 2px; }
.turn { display: flex; flex-direction: column; gap: 10px; }
.question {
  align-self: flex-end;
  max-width: min(680px, 86%);
  padding: 10px 14px;
  border-radius: 14px 14px 4px 14px;
  background: var(--erp-color-brand);
  color: var(--erp-color-text-inverse);
  p { margin: 0; font-size: 14px; line-height: 21px; white-space: pre-wrap; }
}
.question-attachment {
  margin-top: 6px;
  font-size: 12px;
  summary { cursor: pointer; opacity: 0.85; }
  pre { max-height: 220px; margin: 6px 0 0; overflow: auto; font: inherit; white-space: pre-wrap; opacity: 0.9; }
}
.web-mark { display: inline-block; margin-top: 4px; padding: 0 6px; border-radius: 999px; background: rgb(255 255 255 / 22%); font-size: 10px; }

.answer { display: flex; flex-direction: column; gap: 14px; max-width: 920px; padding: 18px 20px; }
.answer--busy { flex-direction: row; align-items: center; gap: 12px; color: var(--erp-color-text-secondary); font-size: 13px; }
.answer--failed { align-items: flex-start; }
.thinking { display: flex; gap: 4px; i { width: 7px; height: 7px; border-radius: 50%; background: var(--erp-color-brand); animation: pulse 1.2s infinite; &:nth-child(2) { animation-delay: 0.2s; } &:nth-child(3) { animation-delay: 0.4s; } } }

.block h3 { margin: 0 0 8px; color: var(--erp-color-text-secondary); font-size: 12px; font-weight: 600; letter-spacing: 0.05em; }
.conclusion { margin: 0; color: var(--erp-color-text-primary); font-size: 15px; line-height: 25px; white-space: pre-wrap; }
.block--conclusion { padding-left: 12px; border-left: 3px solid var(--erp-color-brand); }
.evidence {
  display: flex; flex-direction: column; gap: 6px; margin: 0; padding: 0; list-style: none;
  li { position: relative; padding-left: 14px; font-size: 13px; line-height: 21px; }
  li::before { content: ''; position: absolute; top: 8px; left: 2px; width: 5px; height: 5px; border-radius: 50%; background: var(--erp-color-text-muted); }
  .source { display: inline-block; margin: 2px 6px 0 0; }
}
.source { padding: 0 7px; border-radius: 999px; background: var(--erp-color-subtle); color: var(--erp-color-text-secondary); font-size: 11px; text-decoration: none; }
a.source { color: var(--erp-color-brand); }
.two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
.block--actions, .block--missing { padding: 12px 14px; border-radius: 12px; ol, ul { margin: 0; padding-left: 18px; } li { margin: 3px 0; font-size: 13px; line-height: 20px; } }
.block--actions { background: color-mix(in srgb, #2b8a3e 9%, transparent); }
.block--missing { background: color-mix(in srgb, var(--el-color-warning) 12%, transparent); }
.draft-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; h3 { margin: 0; } .el-button { margin-left: auto; } }
.draft {
  margin: 0;
  padding: 14px 16px;
  border: 1px solid var(--erp-color-border-subtle);
  border-radius: 12px;
  background: var(--erp-input-surface);
  color: var(--erp-color-text-primary);
  font: 14px/1.65 var(--erp-font-body);
  white-space: pre-wrap;
}
.refs { display: flex; flex-direction: column; gap: 6px; padding-top: 12px; border-top: 1px dashed var(--erp-color-border); }
.ref-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.ref-label { width: 44px; color: var(--erp-color-text-muted); font-size: 11px; }
.chip {
  padding: 2px 9px;
  border: 1px solid var(--erp-color-border-subtle);
  border-radius: 999px;
  background: var(--erp-color-surface);
  color: var(--erp-color-text-secondary);
  font: inherit;
  font-size: 11px;
  text-decoration: none;
}
.chip--method { cursor: pointer; &:hover { border-color: var(--erp-color-brand); color: var(--erp-color-brand); } }
.chip--link { color: var(--erp-color-brand); }

.group-list {
  gap: 2px;
  overflow: auto;
  button {
    display: flex; justify-content: space-between; padding: 8px 10px; border: 0; border-radius: var(--erp-radius-control);
    background: transparent; color: var(--erp-color-text-primary); font: inherit; font-size: 13px; text-align: left; cursor: pointer;
    span { color: var(--erp-color-text-muted); font-size: 12px; }
    &:hover { background: var(--erp-color-hover); }
    &.on { background: var(--erp-color-selected); font-weight: 600; }
  }
}
.method-main { display: flex; flex-direction: column; gap: 12px; min-height: 0; overflow: auto; }
.method-search { max-width: 360px; }
.method-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; }
.method-card {
  display: flex; flex-direction: column; gap: 6px; padding: 14px; color: var(--erp-color-text-primary); font: inherit; text-align: left; cursor: pointer;
  strong { font-size: 14px; line-height: 20px; }
  &:hover { border-color: var(--erp-color-brand); }
}
.method-id { color: var(--erp-color-brand); font-size: 11px; font-weight: 600; letter-spacing: 0.05em; }
.method-group { color: var(--erp-color-text-muted); font-size: 11px; }

.websites-body { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 14px; overflow: auto; }
.doc { padding: 18px 20px; h2 { margin: 0 0 10px; font-size: 16px; } }

.markdown {
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 1.75;
  :deep(h2) { margin: 18px 0 8px; font-size: 18px; }
  :deep(h3) { margin: 18px 0 6px; padding-bottom: 4px; border-bottom: 1px solid var(--erp-color-border-subtle); font-size: 15px; }
  :deep(h4), :deep(h5) { margin: 12px 0 4px; font-size: 14px; }
  :deep(p) { margin: 6px 0; }
  :deep(ul), :deep(ol) { margin: 6px 0; padding-left: 20px; }
  :deep(blockquote) { margin: 8px 0; padding: 6px 12px; border-left: 3px solid var(--erp-color-brand); background: var(--erp-color-subtle); }
  :deep(table) { width: 100%; margin: 8px 0; border-collapse: collapse; font-size: 13px; }
  :deep(th), :deep(td) { padding: 6px 8px; border: 1px solid var(--erp-color-border-subtle); text-align: left; vertical-align: top; }
  :deep(th) { background: var(--erp-table-header-background); }
  :deep(code) { padding: 0 4px; border-radius: 4px; background: var(--erp-color-subtle); }
}
.method-group-pill { align-self: flex-start; }
.method-drawer { display: flex; flex-direction: column; gap: 10px; min-height: 200px; }

@keyframes pulse { 0%, 100% { opacity: 0.25; } 50% { opacity: 1; } }

@media (max-width: 900px) {
  .assistant-body, .methods-body { grid-template-columns: 1fr; }
  .thread-list { max-height: 200px; }
  .group-list { flex-direction: row; flex-wrap: wrap; gap: 6px; padding: 10px; button { padding: 4px 10px; border: 1px solid var(--erp-color-border-subtle); border-radius: 999px; span { margin-left: 4px; } } }
}
.file-chip { display: inline-flex; align-items: center; gap: 5px; max-width: 280px; padding: 2px 6px 2px 8px; border-radius: 12px;
  background: color-mix(in srgb, var(--erp-color-primary) 10%, transparent); color: var(--erp-color-text-primary); font-size: 12px; line-height: 20px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  small { color: var(--erp-color-text-muted); }
  button { display: inline-flex; border: 0; padding: 2px; background: none; color: var(--erp-color-text-muted); cursor: pointer; border-radius: 50%; }
  button:hover { color: var(--erp-color-text-primary); background: color-mix(in srgb, var(--erp-color-text-muted) 16%, transparent); } }
.file-chip--sent { margin: 4px 6px 0 0; padding-right: 8px; }
.file-thumb { width: 22px; height: 22px; border-radius: 4px; object-fit: cover; flex: none; }
.stage-pill { margin-left: 10px; padding: 1px 10px; border-radius: 999px; font-size: 12px; font-weight: 500; vertical-align: 2px;
  background: color-mix(in srgb, var(--erp-color-brand) 14%, transparent); color: var(--erp-color-text-primary); }
</style>
