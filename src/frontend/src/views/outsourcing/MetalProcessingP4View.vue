<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { AxiosError } from 'axios'
import { Refresh, ArrowLeft } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import {
  fetchP4Source, fetchP4Sources, newP4RequestId, fetchP4SourceClosurePreview, registerP4SourceCompletion, closeP4Source,
} from '@/api/metalProcessingP4'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { canOpenPage } from '@/router/pageAccess'
import type { P4Source } from '@/types/metalProcessingP4'

type DialogMode = 'source-completion' | 'source-close'

const router = useRouter()
const sourceStatus = ref('ALL')
const sources = ref<P4Source[]>([])
const source = ref<P4Source | null>(null)
const loading = ref(false)
const detailLoading = ref(false)
const error = ref('')
const search = ref('')
const dialog = ref<DialogMode | null>(null)
const saving = ref(false)
const auth = useAuthStore()
const route = useRoute()
const listPath = '/workshop/outsourcing'
const canOpenList = computed(() => canOpenPage('workshop-outsourcing', auth))
function back() {
  void router.push(canOpenList.value ? listPath
    : source.value?.production_task_id ? { name: 'production-task-detail', params: { taskId: source.value.production_task_id } }
      : { name: 'workshop-scheduling' })
}
const dialogError = ref('')
const uncertainOutcome = ref(false)
let listRequest = 0
let detailRequest = 0
let pendingRequest: { signature: string; id: string; etag: string } | null = null
const contextLoading = ref(false)
const sourceContext = ref<P4Source | null>(null)
let contextRequest = 0
const actionPermissions: Record<DialogMode, string> = {
  'source-completion': 'register_metalprocessingcompletion', 'source-close': 'close_metalprocessingsource',
}
function canAct(mode: DialogMode): boolean {
  return Boolean(auth.user?.is_superuser || auth.hasPermission(`material_issues.${actionPermissions[mode]}`))
}
const sourceBlockers = computed(() => Object.values(source.value?.blockers || {}).flat())

const today = () => {
  const date = new Date()
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
const sourceCompletionForm = ref({ pieces: '', date: today() })
const sourceCloseForm = ref({ remark: '' })
const submitDisabled = computed(() => contextLoading.value
  || (dialog.value === 'source-completion' && !sourceContext.value?.can_register)
  || (dialog.value === 'source-close' && !sourceContext.value?.can_close))
const submitLabel = computed(() => ({ 'source-completion': '确认登记', 'source-close': '填写备注并结清' } as Record<DialogMode, string>)[dialog.value || 'source-completion'])
const dialogVisible = computed({ get: () => Boolean(dialog.value), set: (value: boolean) => { if (!value) resetDialog() } })

const filteredSources = computed(() => {
  const query = search.value.trim().toLowerCase()
  return sources.value.filter(row => (sourceStatus.value === 'ALL' || row.status === sourceStatus.value)
    && (!query || [row.issue_number, row.part_name, row.component_identity].some(value => String(value || '').toLowerCase().includes(query))))
})
const entryFilters = computed(() => Object.fromEntries(['production_task_id', 'product_line_id', 'issue_id'].flatMap(key => {
  const value = route?.query?.[key]
  return typeof value === 'string' && value ? [[key, value]] : []
})))
const dialogTitle = computed(() => ({
  'source-completion': '登记加工完成', 'source-close': '金工来源 · 备注结清',
} as Record<DialogMode, string>)[dialog.value || 'source-completion'])

function errorText(value: unknown, fallback: string): string {
  if (!(value instanceof AxiosError)) return value instanceof Error ? value.message : fallback
  const data = value.response?.data as { error?: { message?: string }; detail?: string } | undefined
  return data?.error?.message || data?.detail || fallback
}

function formatTime(value: string): string {
  const date = new Date(value)
  return value && !Number.isNaN(date.getTime()) ? date.toLocaleString('zh-CN', { hour12: false }) : '—'
}
function positiveInteger(value: string, maximum = 2147483647): number {
  if (!/^\d+$/.test(value.trim())) return 0
  const parsed = Number(value)
  return Number.isSafeInteger(parsed) && parsed > 0 && parsed <= maximum ? parsed : 0
}
function resetDialog(): void {
  if (saving.value) return
  if (uncertainOutcome.value) {
    dialogError.value = '上次保存结果尚未确认，请点击保存重试原请求，避免重复登记。'
    return
  }
  dialog.value = null
  ++contextRequest
  contextLoading.value = false
  dialogError.value = ''
  pendingRequest = null
}
function beginDialog(mode: DialogMode): boolean {
  if (!canAct(mode) || saving.value || uncertainOutcome.value) return false
  dialogError.value = ''
  pendingRequest = null
  dialog.value = mode
  return true
}
function writeRequest(target: string, payload: Record<string, unknown>, etag = '') {
  const signature = JSON.stringify({ mode: dialog.value, target, payload })
  if (pendingRequest && pendingRequest.signature !== signature && uncertainOutcome.value) {
    throw new Error('上次保存结果尚未确认，请恢复原内容后重试。')
  }
  if (!pendingRequest || pendingRequest.signature !== signature) {
    pendingRequest = { signature, id: newP4RequestId(), etag }
  }
  return pendingRequest
}

async function loadAllSources(filters: Record<string, unknown> = entryFilters.value): Promise<P4Source[]> {
  const first = await fetchP4Sources({ ...filters, page: 1, page_size: 100 })
  const rows = [...first.data]
  for (let page = 2; page <= first.meta.total_pages; page++) {
    rows.push(...(await fetchP4Sources({ ...filters, page, page_size: 100 })).data)
  }
  return rows
}

async function loadSources(): Promise<void> {
  if (saving.value || dialog.value) return
  const request = ++listRequest
  loading.value = true; error.value = ''
  try {
    const requestedId = typeof route.query?.source_issue_line_id === 'string' ? route.query.source_issue_line_id : ''
    const sourceResult = await loadAllSources()
    if (request !== listRequest) return
    sources.value = sourceResult
    if (requestedId && !sources.value.some(row => row.issue_line_id === requestedId)) {
      source.value = null
      throw new Error('所选金工来源已不可访问或不在当前筛选范围，请重新选择。')
    }
    const current = sources.value.find(row => row.issue_line_id === (requestedId || source.value?.issue_line_id)) || sources.value[0]
    if (current) await selectSource(current)
    else { ++detailRequest; source.value = null }
  } catch (value) {
    if (request === listRequest) error.value = errorText(value, '外发材料数据加载失败，请稍后重试。')
  } finally { if (request === listRequest) loading.value = false }
}

async function selectSource(row: P4Source): Promise<void> {
  if (saving.value || dialog.value) return
  const request = ++detailRequest
  detailLoading.value = true
  source.value = null
  try {
    const detail = await fetchP4Source(row.issue_line_id)
    if (request === detailRequest) source.value = detail
  } catch (value) {
    if (request === detailRequest) error.value = errorText(value, '来源详情加载失败。')
  } finally { if (request === detailRequest) detailLoading.value = false }
}

async function openSourceOperation(mode: DialogMode): Promise<void> {
  if (!source.value || !beginDialog(mode)) return
  const id = source.value.issue_line_id
  sourceContext.value = null
  sourceCompletionForm.value = { pieces: '', date: today() }
  sourceCloseForm.value = { remark: '' }
  const request = ++contextRequest
  contextLoading.value = true
  try {
    const detail = mode === 'source-close' ? await fetchP4SourceClosurePreview(id) : await fetchP4Source(id)
    if (request !== contextRequest || dialog.value !== mode) return
    sourceContext.value = detail
    if (!detail.etag || !(mode === 'source-completion' ? detail.can_register : detail.can_close)) {
      dialogError.value = Object.values(detail.blockers || {}).flat().join('；') || (detail.status === 'CLOSED' ? '该来源已结清，不能继续登记或结清。' : '当前来源不满足操作条件，请刷新核对。')
    }
  } catch (value) {
    if (request === contextRequest) dialogError.value = errorText(value, '加工来源信息加载失败，请关闭弹窗后重试。')
  } finally { if (request === contextRequest) contextLoading.value = false }
}

async function submit(): Promise<void> {
  if (!dialog.value || saving.value || contextLoading.value) return
  if (!canAct(dialog.value)) { dialogError.value = '当前账号没有执行此操作的权限。'; return }
  saving.value = true; dialogError.value = ''
  let sent = false
  let saved = false
  try {
    if (dialog.value === 'source-completion' && sourceContext.value?.etag) {
      const context = sourceContext.value
      if (!context.etag || !context.can_register || context.status !== 'OPEN') throw new Error('当前来源不能继续登记加工完成，请刷新核对。')
      const pieces = positiveInteger(sourceCompletionForm.value.pieces, 99_999_999_999_999)
      if (!pieces || !sourceCompletionForm.value.date) throw new Error('请填写正整数合格完成支数和完成日期。')
      if (pieces > context.remaining_completion_pieces) throw new Error('本次完成支数超过剩余可登记数量，累计不能超过已领支数。')
      const payload = { good_pieces: pieces, completion_date: sourceCompletionForm.value.date }
      const request = writeRequest(context.issue_line_id, payload, context.etag)
      sent = true
      await registerP4SourceCompletion(context.issue_line_id, { request_id: request.id, ...payload }, request.etag)
    } else if (dialog.value === 'source-close' && sourceContext.value?.etag) {
      const context = sourceContext.value
      if (!context.etag || !context.can_close || context.status !== 'OPEN' || context.reserved_pieces > 0) throw new Error('当前来源不能结清；存在待外发占用时，请先处理交接或取消分配。')
      const remark = sourceCloseForm.value.remark.trim()
      if (!remark || remark.length > 1000) throw new Error('请填写结清备注，去除空格后为 1～1000 字。')
      const payload = { remark }
      const request = writeRequest(context.issue_line_id, payload, context.etag)
      sent = true
      await closeP4Source(context.issue_line_id, { request_id: request.id, ...payload }, request.etag)
    } else {
      throw new Error('当前操作缺少有效来源或版本，请关闭弹窗并刷新后重试。')
    }
    saved = true
    uncertainOutcome.value = false
  } catch (value) {
    const status = value instanceof AxiosError ? value.response?.status : undefined
    if (sent) {
      uncertainOutcome.value = !status || status >= 500 || status === 408
      if (!uncertainOutcome.value) pendingRequest = null
    }
    dialogError.value = errorText(value, '操作失败，请核对数量和最新单据状态。')
      + (uncertainOutcome.value ? ' 保存结果尚未确认，请点击保存重试原请求。' : '')
      + (status === 412 || status === 428 ? ' 请关闭弹窗，刷新最新数据后重试。' : '')
  } finally { saving.value = false }
  if (saved) {
    resetDialog()
    ElMessage.success('操作已保存。')
    await loadSources()
    if (error.value) error.value = `操作已保存，但刷新失败：${error.value} 请点击刷新，勿重复登记。`
  }
}

onMounted(() => { void loadSources() })
watch(() => [route.query?.source_issue_line_id, route.query?.issue_id, route.query?.production_task_id, route.query?.product_line_id], () => { void loadSources() })
</script>

<template>
  <section class="p4-page" data-testid="metal-processing-p4-page">
    <header class="p4-heading">
      <div class="heading-title"><ElButton text :icon="ArrowLeft" @click="back">{{ canOpenList ? '返回委外加工' : source?.production_task_id ? '返回生产任务' : '返回排产' }}</ElButton><div><h1>金工完成登记</h1><p>加工完成登记、来源结清及历史记录</p></div></div>
      <ElButton :icon="Refresh" :loading="loading" :disabled="saving || !!dialog" @click="loadSources">刷新</ElButton>
    </header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon class="p4-alert" />
    <div class="p4-layout">
      <aside class="p4-panel p4-source-panel">
        <div class="panel-title"><strong>金工来源</strong><span>{{ filteredSources.length }} 条</span></div>
        <ElInput v-model="search" clearable placeholder="搜索领料单、部位、身份" class="p4-search" />
        <ElSelect v-model="sourceStatus" class="source-status" aria-label="来源状态"><ElOption label="全部来源（含历史）" value="ALL" /><ElOption label="进行中" value="OPEN" /><ElOption label="已结清" value="CLOSED" /></ElSelect>
        <div v-loading="loading" class="source-list">
          <button v-for="row in filteredSources" :key="row.issue_line_id" class="source-item" :class="{ active: source?.issue_line_id === row.issue_line_id }" @click="selectSource(row)">
            <div><strong>{{ row.part_name || '未命名部位' }}</strong><span>{{ row.issue_number }}</span></div>
            <small>{{ row.component_identity }} · {{ row.issued_pieces }} 支</small>
            <div class="source-progress"><span>{{ row.completed_pieces }}/{{ row.issued_pieces }} 支完成</span><span>{{ row.status === 'CLOSED' ? '已结清' : '进行中' }}</span></div>
          </button>
          <ElEmpty v-if="!filteredSources.length && !loading" description="暂无已出库金工管材来源，请先完成领料出库" />
        </div>
      </aside>

      <main v-loading="detailLoading" class="p4-panel p4-detail-panel">
        <template v-if="source">
          <div class="detail-top"><div><span class="eyebrow">来源领料 {{ source.issue_number }}</span><h2>{{ source.part_name || '管材部位' }}</h2><p>{{ source.component_identity }} · 原料 {{ source.bar_count ?? '—' }} 根 / {{ source.meters ?? '—' }} 米</p></div><div class="source-actions"><ElTag :type="source.status === 'CLOSED' ? 'info' : 'success'">{{ source.status === 'CLOSED' ? '已结清' : source.status === 'OPEN' ? '进行中' : '来源异常' }}</ElTag><ElButton v-if="canAct('source-completion')" data-testid="source-completion-button" :disabled="!source.can_register || loading || detailLoading" @click="openSourceOperation('source-completion')">登记加工完成</ElButton><ElButton v-if="canAct('source-close')" data-testid="source-close-button" :disabled="!source.can_close || loading || detailLoading" @click="openSourceOperation('source-close')">来源备注结清</ElButton></div></div>
          <div class="metric-grid source-metrics" data-testid="source-summary"><div><span>已领支数</span><strong>{{ source.issued_pieces ?? '—' }}</strong></div><div><span>完成加工</span><strong>{{ source.completed_pieces ?? '—' }}</strong></div><div><span>已交接</span><strong>{{ source.dispatched_pieces ?? '—' }}</strong></div><div><span>待外发占用</span><strong>{{ source.reserved_pieces ?? '—' }}</strong></div><div><span>可继续外发</span><strong class="accent">{{ source.available_pieces ?? '—' }}</strong></div></div>
          <ElAlert v-for="blocker in sourceBlockers" :key="blocker" :title="blocker" type="warning" :closable="false" />

          <section class="flow-section" data-testid="source-processing-history">
            <div class="section-title"><h3>加工完成登记记录</h3><span>按本条领料部位登记，原料不重复扣库</span></div>
            <ElTable :data="source.completions || []" border empty-text="暂无加工完成登记" max-height="192"><ElTableColumn prop="completion_date" label="完成日期" width="130" /><ElTableColumn align="center" header-align="center" prop="good_pieces" label="合格完成支数" width="130" /><ElTableColumn prop="actor_name" label="操作人" min-width="100" /><ElTableColumn label="登记时间" min-width="180"><template #default="{ row }">{{ formatTime(row.created_at) }}</template></ElTableColumn></ElTable>
            <div v-if="source.closure" class="source-closure-record" data-testid="source-closure-history"><strong>来源结清记录</strong><p>结清时未完成 {{ source.closure.quantities.unfinished_pieces }} 支，完成未交接 {{ source.closure.quantities.unallocated_pieces }} 支；差额保留。</p><p class="preserve-lines">{{ source.closure.remark }}</p><small>{{ source.closure.actor_name }} · {{ formatTime(source.closure.created_at) }}</small><p>来源已停止登记和继续外发；已交接的外发单可继续登记回货。</p></div>
          </section>
        </template>
        <ElEmpty v-else description="请从左侧选择金工来源" />
      </main>
    </div>
    <AppWindowDialog v-model="dialogVisible" :title="dialogTitle" :width="840" :height="640" destroy-on-close :close-on-click-modal="false" :show-close="!saving && !uncertainOutcome" :close-on-press-escape="!saving && !uncertainOutcome"><ElAlert v-if="dialogError" :title="dialogError" type="error" :closable="false" show-icon class="p4-alert" /><ElForm label-width="120px" class="p4-form" :disabled="saving || uncertainOutcome || contextLoading">
      <div v-loading="contextLoading" class="source-operation-dialog" :data-testid="dialog === 'source-completion' ? 'source-completion-dialog' : 'source-close-dialog'">
        <template v-if="sourceContext">
          <div class="original-good-identity"><div><span>部位 / 来源领料</span><strong>{{ sourceContext.part_name }} · {{ sourceContext.issue_number }}</strong></div><div><span>原材料追溯</span><strong>{{ sourceContext.issued_pieces ?? '—' }} 支 → {{ sourceContext.bar_count ?? '—' }} 根 / {{ sourceContext.meters ?? '—' }} 米</strong></div></div>
          <template v-if="dialog === 'source-completion'">
            <div class="metric-grid two-metrics" data-testid="source-completion-summary"><div><span>累计合格完成</span><strong>{{ sourceContext.completed_pieces ?? '—' }} 支</strong></div><div><span>本次最多可登记</span><strong>{{ sourceContext.remaining_completion_pieces ?? '—' }} 支</strong></div></div>
            <div class="original-good-fields"><ElFormItem label="本次合格完成" required><ElInput class="outsourcing-number-input" v-model="sourceCompletionForm.pieces" data-testid="source-completion-pieces" inputmode="numeric" placeholder="填写正整数"><template #append>支</template></ElInput></ElFormItem><ElFormItem label="完成日期" required><ElDatePicker v-model="sourceCompletionForm.date" data-testid="source-completion-date" type="date" value-format="YYYY-MM-DD" /></ElFormItem></div>
            <p class="operation-note">只登记实际合格完成支数；累计不能超过已领 {{ sourceContext.issued_pieces ?? '—' }} 支。本次不入半成品仓，也不产生报工计薪或报废记录。</p>
          </template>
          <template v-else>
            <div class="metric-grid source-metrics" data-testid="source-close-summary"><div><span>已领</span><strong>{{ sourceContext.issued_pieces ?? '—' }}</strong></div><div><span>已完成</span><strong>{{ sourceContext.completed_pieces ?? '—' }}</strong></div><div><span>已交接</span><strong>{{ sourceContext.dispatched_pieces ?? '—' }}</strong></div><div><span>待外发占用</span><strong>{{ sourceContext.reserved_pieces ?? '—' }}</strong></div><div><span>当前可外发</span><strong>{{ sourceContext.available_pieces ?? '—' }}</strong></div></div>
            <div class="source-close-difference" data-testid="source-close-difference">未完成 <strong>{{ sourceContext.unfinished_pieces ?? '—' }} 支</strong><span>完成未交接 <strong>{{ sourceContext.unallocated_pieces ?? '—' }} 支</strong></span><small>差额保留，不计为报废</small></div>
            <ElFormItem label="结清备注" required><ElInput v-model="sourceCloseForm.remark" data-testid="source-close-remark" type="textarea" :rows="4" maxlength="1000" show-word-limit placeholder="说明该来源停止加工及交接的原因，实际数量和差额保留" /></ElFormItem>
            <p class="operation-note">仅结清当前金工来源，之后停止登记和继续外发；已交接的外发单继续回货。原实际数量与库存不变。</p>
          </template>
        </template>
        <ElEmpty v-else-if="!contextLoading" description="来源加载失败，请关闭弹窗后重试" :image-size="64" />
      </div>
    </ElForm><template #footer><ElButton :disabled="saving || uncertainOutcome" @click="resetDialog">取消</ElButton><ElButton data-testid="p4-dialog-submit" type="primary" :loading="saving" :disabled="submitDisabled" @click="submit">{{ submitLabel }}</ElButton></template></AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
.p4-form :deep(.outsourcing-number-input .el-input__inner) { text-align:center; }
.source-status { width:100%; margin-bottom:14px; }
.p4-page { min-height:100%; padding:24px 28px 36px; background:var(--erp-page-background); color:var(--erp-color-text-primary); }
.p4-heading { display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; }.heading-title { display:flex; align-items:flex-start; gap:16px; }.heading-title h1 { margin:0; font-size:25px; }.heading-title p { margin:6px 0 0; color:var(--erp-color-text-secondary); }.heading-title .el-button { margin-top:2px; }
.p4-alert { margin-bottom:14px; }.p4-layout { display:grid; grid-template-columns:330px minmax(0,1fr); gap:16px; align-items:start; }.p4-panel { background:var(--erp-color-surface); border:1px solid var(--erp-color-border); border-radius:8px; box-shadow:0 5px 18px color-mix(in srgb, var(--erp-shadow-color) 5%, transparent); }.p4-source-panel { min-height:610px; padding:14px; }.p4-detail-panel { min-height:610px; padding:20px; }.panel-title,.section-title { display:flex; align-items:center; justify-content:space-between; gap:12px; }.panel-title strong { font-size:16px; }.panel-title span,.section-title span { color:var(--erp-color-text-secondary); font-size:12px; }.p4-search { margin:14px 0; }.source-list { display:flex; flex-direction:column; gap:8px; max-height:520px; overflow:auto; }.source-item { border:1px solid var(--erp-color-border); border-radius:6px; padding:11px 12px; background:var(--erp-color-surface); text-align:left; cursor:pointer; }.source-item:hover,.source-item.active { border-color:var(--erp-color-brand); background:var(--erp-color-selected); }.source-item div:first-child { display:flex; justify-content:space-between; gap:8px; }.source-item small { display:block; color:var(--erp-color-text-secondary); margin:5px 0 9px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }.source-item span,.source-progress { color:var(--erp-color-text-secondary); font-size:12px; }.source-progress { display:flex; justify-content:space-between; }.detail-top { display:flex; justify-content:space-between; align-items:flex-start; }.eyebrow { color:var(--erp-color-text-secondary); font-size:12px; }.detail-top h2 { margin:5px 0; font-size:22px; }.detail-top p { margin:0 0 18px; color:var(--erp-color-text-secondary); }.metric-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:18px; }.metric-grid div { border:1px solid var(--erp-color-border); border-radius:6px; padding:12px 14px; background:var(--erp-color-subtle); }.metric-grid span { display:block; color:var(--erp-color-text-secondary); font-size:12px; }.metric-grid strong { display:block; margin-top:6px; font-size:22px; }.metric-grid .accent { color:var(--erp-color-brand); }.flow-section { margin-top:18px; padding-top:16px; border-top:1px solid var(--erp-color-border-subtle); }.section-title { margin-bottom:10px; }.section-title h3 { margin:0; font-size:15px; }.p4-form { padding:8px 12px; }.p4-form .el-select,.p4-form .el-input,.p4-form .el-date-editor { width:100%; }
.original-good-identity { display:grid; grid-template-columns:1fr 1fr; gap:16px; padding:12px 14px; background:var(--erp-color-subtle); border:1px solid var(--erp-color-border); border-radius:6px; }.original-good-identity span { display:block; color:var(--erp-color-text-secondary); font-size:12px; margin-bottom:6px; }.original-good-identity strong { font-size:14px; }.original-good-fields { display:grid; grid-template-columns:1fr 1fr; gap:0 16px; }
.source-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; align-items:center; gap:8px; max-width:470px; }.source-actions .el-button { margin:0; }.source-metrics { grid-template-columns:repeat(5,minmax(0,1fr)); }.source-closure-record { margin-top:12px; padding:14px; background:var(--erp-color-subtle); border:1px solid var(--erp-color-border); border-radius:6px; font-size:13px; line-height:1.6; }.source-closure-record p { margin:6px 0; }.source-closure-record small { color:var(--erp-color-text-secondary); }.preserve-lines { white-space:pre-wrap; overflow-wrap:anywhere; }.source-operation-dialog { min-height:220px; }.source-operation-dialog .metric-grid { margin-top:18px; }.source-operation-dialog .two-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); }.source-operation-dialog .source-metrics strong { font-size:20px; }.source-operation-dialog .source-metrics div { padding:12px 10px; }.source-close-difference { display:flex; align-items:center; flex-wrap:wrap; gap:8px; padding:12px 14px; margin-bottom:18px; background:var(--erp-color-warning-soft); border:1px solid var(--erp-color-warning-border); border-radius:5px; color:var(--erp-color-warning); }.source-close-difference span { margin-left:12px; }.source-close-difference small { margin-left:auto; }.operation-note { margin:16px 0; padding:10px 12px; border-left:3px solid var(--erp-color-success-border); background:var(--erp-color-success-soft); font-size:12px; line-height:1.8; color:var(--erp-color-success); }.source-operation-dialog :deep(.el-textarea__inner) { padding-bottom:26px; }
@media (max-width:1200px) { .p4-layout { grid-template-columns:260px minmax(0,1fr); }.metric-grid { grid-template-columns:repeat(2,1fr); } }
@media (max-width:1400px) { .detail-top { flex-wrap:wrap; }.source-actions { justify-content:flex-start; max-width:none; margin-bottom:16px; }.source-metrics { grid-template-columns:repeat(5,minmax(0,1fr)); }.source-metrics div { padding:10px 8px; }.source-metrics strong { font-size:20px; } }
@media (max-width:640px) { .original-good-fields,.original-good-identity { grid-template-columns:1fr; }.source-operation-dialog .source-metrics { grid-template-columns:repeat(3,minmax(0,1fr)); }.source-close-difference span { margin-left:0; }.source-close-difference small { margin-left:0; } }
</style>
