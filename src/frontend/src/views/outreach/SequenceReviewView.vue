<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, Refresh } from '@element-plus/icons-vue'

import { editSequenceLetter, fetchSequence, outreachDate, outreachErrorMessage, sequenceAction, updateSequenceValues } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { LetterVariant, SequenceDetail, SequenceValueName } from '@/types/outreach'
import { issueText, markSentences, sequenceStatusType, valueLabels, valueLimits } from './sequenceDisplay'
import InboundHistory from './InboundHistory.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_sequence'))
const canChange = computed(() => authStore.hasPermission('outreach.change_sequence'))

const loading = ref(false)
const busy = ref('')
const errorMessage = ref('')
const saveError = ref('')
const detail = ref<SequenceDetail | null>(null)
const etag = ref('')
const step = ref(1)
const showChinese = ref(true)
const form = reactive<Record<SequenceValueName, string>>({ brand: '', product_category: '', buyer_need: '', custom_paragraph: '', review_paragraph: '' })
const variant = ref<LetterVariant>('STANDARD')
const editing = ref(false)
const viewLocal = ref(true)
const letterForm = reactive({ subject: '', body: '' })

const id = computed(() => String(route.params.id))
const reviewing = computed(() => detail.value?.status === 'PENDING_REVIEW' && canChange.value)
const generation = computed(() => detail.value?.generation)
const draft = computed(() => detail.value?.drafts.find((item) => item.step_number === step.value))
const valueNames: SequenceValueName[] = ['brand', 'product_category', 'buyer_need', 'custom_paragraph', 'review_paragraph']
const paragraphNames: SequenceValueName[] = ['custom_paragraph', 'review_paragraph']
const dirty = computed(() => {
  const values = generation.value?.values ?? {}
  return valueNames.some((name) => (form[name] ?? '') !== (values[name] ?? '')) || variant.value !== generation.value?.variant
})
const bodyPieces = computed(() => (draft.value ? markSentences(draft.value.body, draft.value.emphasis ?? []) : []))
const hasLocal = computed(() => !!detail.value?.local_language && !!draft.value?.body_local)
const showingLocal = computed(() => hasLocal.value && viewLocal.value && !editing.value)
const sendingLabel = computed(() => (detail.value?.local_language && !detail.value.send_english ? `${detail.value.local_language_label}版` : '英文版'))
const translateFailed = computed(() => (generation.value?.warnings ?? []).some((line) => line.startsWith('翻译成')))

function setSendEnglish(english: boolean) {
  return run('language', () => sequenceAction(id.value, 'send-language', etag.value, { english }), english ? '这组改发英文版' : `这组发${detail.value?.local_language_label}版`)
}

function retranslate() {
  return run('translate', () => sequenceAction(id.value, 'retranslate', etag.value), '已重新翻译')
}
const evidenceByRef = computed(() => Object.fromEntries((detail.value?.evidence ?? []).map((item) => [item.ref, item])))

function apply(result: { data: SequenceDetail; etag: string | null }) {
  detail.value = result.data
  etag.value = result.etag ?? ''
  const values = result.data.generation.values ?? {}
  for (const name of valueNames) form[name] = values[name] ?? ''
  variant.value = result.data.generation.variant ?? 'STANDARD'
  if (!result.data.drafts.some((item) => item.step_number === step.value)) step.value = 1
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    apply(await fetchSequence(id.value))
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

async function run(name: string, task: () => Promise<{ data: SequenceDetail; etag: string | null }>, done: string) {
  busy.value = name
  saveError.value = ''
  try {
    apply(await task())
    ElMessage.success(done)
  } catch (error) {
    saveError.value = outreachErrorMessage(error)
  } finally {
    busy.value = ''
  }
}

const editedLetters = computed(() => generation.value?.edited_letters ?? [])

function startEdit() {
  if (!draft.value) return
  letterForm.subject = draft.value.subject
  letterForm.body = draft.value.body
  editing.value = true
}

async function saveLetter() {
  await run('letter', () => editSequenceLetter(id.value, step.value, { ...letterForm }, etag.value), `第 ${step.value} 封已保存`)
  if (!saveError.value) editing.value = false
}

async function saveValues() {
  if (editedLetters.value.length) {
    try {
      await ElMessageBox.confirm(`第 ${editedLetters.value.join('、')} 封是你直接改过的，保存后会按新的填空重新生成，覆盖你改的内容。`,
        '覆盖改过的信', { confirmButtonText: '保存并覆盖', cancelButtonText: '取消', type: 'warning' })
    } catch { return }
  }
  const payload: Record<string, string> = { variant: variant.value }
  for (const name of valueNames) payload[name] = form[name]
  return run('save', () => updateSequenceValues(id.value, payload, etag.value), '已更新，5 封信已按新的内容重新生成')
}

async function approve() {
  if (editing.value) { saveError.value = '第 ' + step.value + ' 封还在修改，请先保存或取消。'; return }
  if (dirty.value) { saveError.value = '有修改还没保存，请先点「保存修改」或撤销修改。'; return }
  const count = detail.value?.drafts.length ?? 0
  try {
    await ElMessageBox.confirm(`通过后 ${count} 封信（${sendingLabel.value}）会按发送日排进队列：第 1 封马上排队，后面的按间隔自动发。之后发现问题可以「停止」，还没发的就不发了。`,
      '确认通过', { confirmButtonText: '通过并排队', cancelButtonText: '再看看', type: 'warning' })
  } catch { return }
  await run('approve', () => sequenceAction(id.value, 'approve', etag.value), '已通过，已排进发送队列')
}

async function regenerate(forceResearch: boolean) {
  try {
    await ElMessageBox.confirm(forceResearch
      ? '重新研究这家公司的资料，再重新填空。会调用 2 次 AI，大约需要一分钟；你改过的内容会被覆盖。'
      : '用已有的研究摘要重新填空。会调用 1 次 AI；你改过的内容会被覆盖。', '重新生成', { confirmButtonText: '重新生成', cancelButtonText: '取消' })
  } catch { return }
  await run('regenerate', () => sequenceAction(id.value, 'regenerate', etag.value, { force_research: forceResearch }), '已重新生成')
}

async function withNote(action: 'discard' | 'stop') {
  const title = action === 'discard' ? '放弃这组开发信' : '停止发送'
  const message = action === 'discard' ? '这组信不会发出。之后可以给这个联系人重新生成。原因（选填）：' : '还没发出的信全部取消，已经发出的不受影响。原因（选填）：'
  let note = ''
  try {
    note = (await ElMessageBox.prompt(message, title, { confirmButtonText: title.slice(0, 2), cancelButtonText: '取消', inputValue: '' })).value || ''
  } catch { return }
  await run(action, () => sequenceAction(id.value, action, etag.value, { note }), action === 'discard' ? '已放弃' : '已停止')
}

function aiCheck() {
  return run('check', () => sequenceAction(id.value, 'ai-check', etag.value), '检查完了')
}

function reset() {
  if (detail.value) apply({ data: detail.value, etag: etag.value })
  saveError.value = ''
}

function refs(name: string): string[] {
  return generation.value?.evidence_refs?.[name] ?? []
}

function isEdited(name: string) {
  return generation.value?.edited_by_reviewer?.includes(name) ?? false
}

function sentLabel(item: SequenceDetail['drafts'][number]) {
  if (item.sent_at) return `${outreachDate(item.sent_at)} 已发出`
  if (item.message_status) return item.message_status_label
  return `第 ${item.day_offset} 天发`
}

watch([id, step], () => { editing.value = false })
watch(id, () => { void load() })
onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page sequence-review erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看开发信" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div class="title">
            <el-button link :icon="ArrowLeft" @click="router.push({ name: 'outreach-sequences' })">开发信审核</el-button>
            <h1>{{ detail ? `${detail.company_name} · ${detail.contact_name || detail.to_email}` : '开发信' }}</h1>
            <p v-if="detail">
              <el-tag :type="sequenceStatusType(detail.status)" size="small" effect="light">{{ detail.status_label }}</el-tag>
              <span>收件人 {{ detail.to_email }}</span>
              <span>· 发件 {{ detail.mailbox || '—' }}</span>
              <span v-if="detail.reply_to">· 回复到 {{ detail.reply_to }}</span>
              <span>· 模板 {{ detail.template_version }}（{{ detail.language_code }}）</span>
              <span v-if="detail.reviewed_at">· {{ detail.reviewed_by_name }} 于 {{ outreachDate(detail.reviewed_at) }} 审核</span>
            </p>
            <p v-if="detail?.stop_reason" class="stop">{{ detail.stop_reason }}</p>
          </div>
          <div class="actions">
            <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
            <template v-if="reviewing">
              <el-dropdown trigger="click" :disabled="!!busy" @command="(cmd: string) => regenerate(cmd === 'research')">
                <el-button :loading="busy === 'regenerate'">重新生成</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="fill">只重新填空（1 次 AI）</el-dropdown-item>
                    <el-dropdown-item command="research">重新研究再填空（2 次 AI）</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <el-button :disabled="!!busy" :loading="busy === 'discard'" @click="withNote('discard')">放弃</el-button>
              <el-button type="primary" :disabled="!!busy" :loading="busy === 'approve'" @click="approve">通过并排队</el-button>
            </template>
            <el-button v-if="canChange && (detail?.status === 'ACTIVE' || detail?.status === 'PAUSED')" type="danger" plain
              :disabled="!!busy" :loading="busy === 'stop'" @click="withNote('stop')">停止发送</el-button>
          </div>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>
      <el-alert v-if="saveError" class="save-error" :title="saveError" type="error" show-icon @close="saveError = ''" />

      <div v-if="detail && generation" v-loading="loading" class="review-grid">
        <aside class="side">
          <section class="erp-list-data panel">
            <h2>
              AI 填的内容
              <el-tag size="small" :type="generation.variant === 'STANDARD' ? 'success' : 'info'" effect="plain">{{ generation.variant === 'STANDARD' ? '标准版' : '询问版' }}</el-tag>
              <el-tag v-if="generation.needs_attention" size="small" type="warning" effect="light">需要特别留意</el-tag>
            </h2>
            <ul v-if="generation.issues.length || generation.warnings.length" class="issues">
              <li v-for="line in generation.issues" :key="`i${line}`" class="warning">{{ issueText(line) }}</li>
              <li v-for="line in generation.warnings" :key="`w${line}`" class="info">{{ line }}</li>
            </ul>

            <el-form label-position="top" @submit.prevent>
              <el-form-item v-for="name in valueNames" :key="name">
                <template #label>
                  <span class="value-label">
                    {{ valueLabels[name] }}
                    <el-tag v-if="isEdited(name)" size="small" type="info" effect="plain">人工改过</el-tag>
                    <el-tooltip v-for="ref in refs(name)" :key="ref" placement="top" :show-after="200" :content="evidenceByRef[ref]?.text.slice(0, 240) || '证据已不存在'">
                      <el-tag size="small" class="ref" effect="plain">{{ ref }}</el-tag>
                    </el-tooltip>
                  </span>
                </template>
                <el-input v-model="form[name]" :disabled="!reviewing || !!busy" :maxlength="valueLimits[name]" show-word-limit
                  :type="paragraphNames.includes(name) ? 'textarea' : 'text'" :autosize="{ minRows: 3, maxRows: 8 }"
                  :placeholder="paragraphNames.includes(name) ? '可以不写；不写就整段去掉' : (name === 'brand' ? '不写就用公司名' : '')" />
                <p v-if="generation.values_zh?.[name] && form[name] === generation.values[name]" class="zh">{{ generation.values_zh[name] }}</p>
              </el-form-item>
              <el-form-item label="用哪个版本">
                <el-radio-group v-model="variant" :disabled="!reviewing || !!busy">
                  <el-radio value="STANDARD">标准版</el-radio>
                  <el-radio value="EXPLORATORY">询问版（不提对方品类和需求）</el-radio>
                </el-radio-group>
              </el-form-item>
              <div v-if="reviewing" class="form-actions">
                <el-button type="primary" plain :disabled="!dirty || !!busy" :loading="busy === 'save'" @click="saveValues">保存修改</el-button>
                <el-button :disabled="!dirty || !!busy" @click="reset">撤销修改</el-button>
              </div>
            </el-form>
            <p v-if="generation.notes_zh" class="notes"><strong>AI 说明：</strong>{{ generation.notes_zh }}</p>
          </section>

          <section v-if="detail.research" class="erp-list-data panel">
            <h2>研究摘要 <span class="hint">{{ outreachDate(detail.research.created_at) }} · {{ detail.research.model_name }}</span></h2>
            <p class="summary">{{ detail.research.summary_zh || '—' }}</p>
            <dl class="facts">
              <template v-if="detail.research.products.length">
                <dt>在卖</dt>
                <dd>{{ detail.research.products.map((item) => `${item.name}（${item.evidence_ids.join('、')}）`).join('；') }}</dd>
              </template>
              <template v-if="detail.research.buyer_needs.length">
                <dt>需求</dt>
                <dd>{{ detail.research.buyer_needs.map((item) => `${item.need}（${item.evidence_ids.join('、')}）`).join('；') }}</dd>
              </template>
            </dl>
          </section>

          <section class="erp-list-data panel">
            <h2>收到的邮件</h2>
            <InboundHistory :contact-id="detail.contact_id" />
          </section>

          <section class="erp-list-data panel">
            <h2>资料（证据）</h2>
            <el-empty v-if="!detail.evidence.length" description="这家公司没有任何资料" :image-size="48" />
            <details v-for="item in detail.evidence" :key="item.ref" class="evidence">
              <summary><strong>{{ item.ref }}</strong> {{ item.source }} <span class="hint">{{ item.text.slice(0, 60) }}{{ item.text.length > 60 ? '…' : '' }}</span></summary>
              <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.url }}</a>
              <p>{{ item.text }}</p>
            </details>
          </section>
        </aside>

        <section class="erp-list-data panel letters">
          <div class="letter-bar">
            <el-radio-group v-model="step" size="small">
              <el-radio-button v-for="item in detail.drafts" :key="item.step_number" :value="item.step_number">第 {{ item.step_number }} 封</el-radio-button>
            </el-radio-group>
            <span class="hint">{{ draft ? sentLabel(draft) : '' }}</span>
            <el-tag v-if="editedLetters.includes(step)" size="small" type="info" effect="plain">人工改过</el-tag>
            <el-radio-group v-if="hasLocal && !editing" v-model="viewLocal" size="small">
              <el-radio-button :value="true">{{ detail.local_language_label }}</el-radio-button>
              <el-radio-button :value="false">英文</el-radio-button>
            </el-radio-group>
            <span class="spacer" />
            <template v-if="reviewing && detail.local_language">
              <el-select :model-value="detail.send_english" size="small" style="width: 130px" :disabled="!!busy" @change="setSendEnglish">
                <el-option :value="false" :label="`发${detail.local_language_label}版`" />
                <el-option :value="true" label="发英文版" />
              </el-select>
            </template>
            <el-button v-if="reviewing && (detail.local_language || translateFailed)" size="small" :disabled="!!busy || editing"
              :loading="busy === 'translate'" @click="retranslate">重新翻译</el-button>
            <template v-if="reviewing && draft">
              <template v-if="editing">
                <el-button size="small" type="primary" :loading="busy === 'letter'" :disabled="!!busy && busy !== 'letter'" @click="saveLetter">保存这封</el-button>
                <el-button size="small" :disabled="busy === 'letter'" @click="editing = false">取消</el-button>
              </template>
              <el-button v-else size="small" :disabled="!!busy || dirty" @click="startEdit">修改这封</el-button>
            </template>
            <el-button v-if="reviewing" size="small" :disabled="!!busy || dirty" :loading="busy === 'check'" @click="aiCheck">
              {{ detail.ai_check ? '重新检查' : 'AI 检查' }}
            </el-button>
            <el-switch v-model="showChinese" active-text="中文对照" />
          </div>
          <div v-if="detail.ai_check" class="ai-check" :class="{ clean: !detail.ai_check.problems.length }">
            <p class="ai-check-head">
              <strong>AI 检查</strong>
              <span>{{ detail.ai_check.summary_zh || (detail.ai_check.problems.length ? '' : '没发现问题') }}</span>
              <span class="hint">{{ outreachDate(detail.ai_check.checked_at) }}</span>
            </p>
            <ul v-if="detail.ai_check.problems.length">
              <li v-for="(item, index) in detail.ai_check.problems" :key="index" :class="item.severity" @click="step = item.step">
                <span class="where">第 {{ item.step }} 封 · {{ item.kind_label }}</span>
                <span>{{ item.problem_zh }}</span>
                <q v-if="item.quote">{{ item.quote }}</q>
              </li>
            </ul>
          </div>
          <el-form v-if="draft && editing" class="letter-edit" label-position="top" @submit.prevent>
            <el-form-item label="标题"><el-input v-model="letterForm.subject" maxlength="250" show-word-limit /></el-form-item>
            <el-form-item label="正文"><el-input v-model="letterForm.body" type="textarea" :autosize="{ minRows: 14, maxRows: 30 }" maxlength="6000" show-word-limit /></el-form-item>
          </el-form>
          <div v-else-if="draft" class="letter-pair" :class="{ single: !showChinese }">
            <article class="mail">
              <template v-if="showingLocal">
                <p class="label">{{ detail.local_language_label }}<el-tag v-if="!detail.send_english" size="small" type="success" effect="plain">发这个</el-tag></p>
                <p class="subject">{{ draft.subject_local }}</p>
                <pre>{{ draft.body_local }}</pre>
              </template>
              <template v-else>
                <p class="label">英文（{{ detail.language_code }}）<el-tag v-if="!detail.local_language || detail.send_english || !draft.body_local" size="small" type="success" effect="plain">发这个</el-tag><span v-if="draft.emphasis?.length" class="legend"><mark>黄色</mark>是模板标的重点句</span></p>
                <p class="subject">{{ draft.subject }}</p>
                <pre><template v-for="(piece, index) in bodyPieces" :key="index"><mark v-if="piece.mark">{{ piece.text }}</mark><template v-else>{{ piece.text }}</template></template></pre>
              </template>
            </article>
            <article v-if="showChinese" class="mail zh-mail">
              <p class="label">中文对照（只给你看，不会发出去）</p>
              <template v-if="draft.subject_zh || draft.body_zh">
                <p class="subject">{{ draft.subject_zh }}</p>
                <pre>{{ draft.body_zh }}</pre>
              </template>
              <p v-else class="hint">没有中文对照</p>
            </article>
          </div>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.letter-edit { padding: 4px 2px; }
.letter-edit :deep(textarea) { font-family: inherit; line-height: 1.6; }
.outreach-page.sequence-review.erp-glass-list {
  overflow: auto;
  .page-heading { justify-content: space-between; align-items: flex-start; }
  .title h1 { margin: 4px 0 2px; }
  .title p { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .title p.stop { margin-top: 4px; color: var(--el-color-danger); }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  .save-error { flex: none; }
  .review-grid { display: grid; flex: none; grid-template-columns: minmax(320px, 400px) minmax(0, 1fr); gap: 14px; align-items: start; }
  .side { display: flex; flex-direction: column; gap: 14px; }
  .panel h2 { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 0 0 12px; font-size: 15px; color: var(--el-text-color-primary); }
  .hint { font-size: 12px; font-weight: normal; line-height: 18px; color: var(--erp-color-text-secondary); }
  .issues { margin: 0 0 12px; padding: 0 0 0 16px; font-size: 13px; line-height: 20px; }
  .issues .warning { color: var(--el-color-warning-dark-2); }
  .issues .info { color: var(--erp-color-text-secondary); }
  .value-label { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px; }
  .ref { cursor: help; }
  .zh { margin: 4px 0 0; font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
  .form-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .notes, .summary { margin: 12px 0 0; font-size: 13px; line-height: 20px; color: var(--el-text-color-primary); }
  .summary { margin: 0; }
  .facts { display: grid; grid-template-columns: auto 1fr; gap: 4px 10px; margin: 10px 0 0; font-size: 13px; line-height: 20px; }
  .facts dt { color: var(--erp-color-text-secondary); }
  .facts dd { margin: 0; color: var(--el-text-color-primary); }
  .evidence { padding: 6px 0; border-top: 1px solid var(--el-border-color-lighter); font-size: 13px; color: var(--el-text-color-primary); }
  .evidence summary { cursor: pointer; line-height: 20px; }
  .evidence p { margin: 6px 0 0; line-height: 20px; white-space: pre-wrap; word-break: break-word; }
  .evidence a { font-size: 12px; word-break: break-all; }
  .letter-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 12px; }
  .spacer { flex: 1; }
  .ai-check { margin-bottom: 12px; padding: 10px 12px; border-radius: 8px; font-size: 13px; line-height: 20px;
    background: color-mix(in srgb, var(--el-color-warning) 10%, transparent); color: var(--el-text-color-primary); }
  .ai-check.clean { background: color-mix(in srgb, var(--el-color-success) 10%, transparent); }
  .ai-check-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; margin: 0; }
  .ai-check ul { margin: 6px 0 0; padding: 0; list-style: none; }
  .ai-check li { display: flex; flex-wrap: wrap; gap: 4px 8px; padding: 3px 0; cursor: pointer; }
  .ai-check li .where { flex: none; font-weight: 600; color: var(--el-color-warning-dark-2); }
  .ai-check li.error .where { color: var(--el-color-danger); }
  .ai-check q { color: var(--erp-color-text-secondary); font-style: italic; }
  .letter-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .letter-pair.single { grid-template-columns: 1fr; }
  .mail { padding: 12px 14px; border-radius: 8px; background: var(--el-fill-color-light); color: var(--el-text-color-primary); }
  .zh-mail { background: var(--el-fill-color-lighter); }
  .mail .label { margin: 0 0 8px; font-size: 12px; color: var(--erp-color-text-secondary); }
  .mail .subject { margin: 0 0 10px; font-weight: 600; }
  .mail mark { padding: 0 2px; border-radius: 3px; background: var(--el-color-warning-light-7); color: inherit; }
  .legend { margin-left: 8px; }
  .mail pre { margin: 0; padding: 0; border: 0; background: none; color: inherit; white-space: pre-wrap; word-break: break-word; font: inherit; font-size: 13px; line-height: 21px; }
  @media (max-width: 1100px) { .review-grid, .letter-pair { grid-template-columns: 1fr; } }
}
</style>
