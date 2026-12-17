<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search, Upload } from '@element-plus/icons-vue'

import {
  createLeadCompany, fetchLeadCompanies, fetchLeadCompany, fetchLeadCompanyOptions, queueSequence, leadBulkAction, outreachDate,
  outreachErrorMessage, setLeadGrade, verifyLeadCompany,
} from '@/api/outreach'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import ContactFinderDialog from './ContactFinderDialog.vue'
import InboundHistory from './InboundHistory.vue'
import LeadImportDialog from './LeadImportDialog.vue'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { ImportBatchDetail, LeadCompany, LeadCompanyDetail, LeadCompanyOptions, OutreachContact } from '@/types/outreach'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_leadcompany'))
const canCreate = computed(() => authStore.hasPermission('outreach.add_leadcompany'))
const canChange = computed(() => authStore.hasPermission('outreach.change_leadcompany'))
const canFindSimilar = computed(() => authStore.hasPermission('outreach.add_searchrun'))
const canAssist = computed(() => authStore.hasPermission('outreach.add_assistantthread'))
const list = useOutreachList(fetchLeadCompanies, {
  q: '', grade: '', status: '', country_code: '', verify_status: '', owner: '', company_type: '', import_batch: '', source_channel: '',
  developed: '', letter_stage: '', ordering: '',
})
list.applyQuery(route.query)
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const options = ref<LeadCompanyOptions | null>(null)

const detailVisible = ref(false)
const finderVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<LeadCompanyDetail | null>(null)

const createVisible = ref(false)
const saving = ref(false)
const form = reactive({ name: '', website_url: '', country_code: '', company_type: '', notes: '', full_name: '', title: '', email: '' })

const canGenerate = computed(() => authStore.hasPermission('outreach.add_sequence'))
const generatingId = ref('')

function openSequence(id: string) {
  void router.push({ name: 'outreach-sequence-review', params: { id } })
}

async function generate(contact: OutreachContact) {
  generatingId.value = contact.id
  try {
    ElMessage.success(await queueSequence(contact.id))
    if (detail.value) detail.value = await fetchLeadCompany(detail.value.id)
    void list.load()
  } catch (error) {
    ElMessage({ type: 'error', message: outreachErrorMessage(error), duration: 8000, showClose: true })
  } finally {
    generatingId.value = ''
  }
}

async function openDetail(row: Pick<LeadCompany, 'id'>) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    detail.value = await fetchLeadCompany(row.id)
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

async function reloadDetail() {
  if (!detail.value) return
  try {
    const fresh = await fetchLeadCompany(detail.value.id)
    if (detail.value?.id === fresh.id) detail.value = fresh
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  }
}

// ---- 核验 / 分级 ----
const verifyBusy = ref(false)
const gradeForm = reactive({ visible: false, grade: '', reason: '' })
const verifying = computed(() => ['PENDING', 'RUNNING'].includes(detail.value?.verify_status || ''))
const generating = computed(() => !!detail.value?.contacts.some((contact) => ['PENDING', 'RUNNING'].includes(contact.generate_status)))
const gradeSourceLabel: Record<string, string> = { RULE: '规则', AI: 'AI', MANUAL: '人工' }
const yesNo: Record<string, string> = { yes: '是', no: '否', unclear: '不确定' }
let pollTimer: ReturnType<typeof setInterval> | undefined

function stopPoll() {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = undefined
}

watch([detailVisible, verifying, generating], ([open, checking, writing]) => {
  stopPoll()
  if (!open || !(checking || writing)) return
  pollTimer = setInterval(async () => {
    if (!detail.value) return
    try {
      const fresh = await fetchLeadCompany(detail.value.id)
      if (detail.value?.id === fresh.id) detail.value = fresh
      const busy = ['PENDING', 'RUNNING'].includes(fresh.verify_status)
        || fresh.contacts.some((contact) => ['PENDING', 'RUNNING'].includes(contact.generate_status))
      if (!busy) void list.load()
    } catch {
      stopPoll()
    }
  }, 4000)
})
onBeforeUnmount(stopPoll)

async function reverify() {
  if (!detail.value) return
  verifyBusy.value = true
  try {
    detail.value = await verifyLeadCompany(detail.value.id)
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    verifyBusy.value = false
  }
}

function openGrade() {
  if (!detail.value) return
  Object.assign(gradeForm, { visible: true, grade: detail.value.grade_source === 'MANUAL' ? detail.value.grade : '', reason: '' })
}

async function saveGrade(handBack = false) {
  if (!detail.value) return
  if (!handBack && (!gradeForm.grade || !gradeForm.reason.trim())) {
    ElMessage.warning('请选择等级并写理由')
    return
  }
  verifyBusy.value = true
  try {
    detail.value = await setLeadGrade(detail.value.id, handBack ? '' : gradeForm.grade, handBack ? '' : gradeForm.reason)
    gradeForm.visible = false
    void list.load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    verifyBusy.value = false
  }
}

// ---- 批量 ----
const selected = ref<LeadCompany[]>([])
const tableRef = ref<{ clearSelection: () => void } | null>(null)
const bulkBusy = ref(false)
const assignForm = reactive({ visible: false, ownerId: '' })

async function bulk(action: 'verify' | 'assign' | 'generate', ownerId?: string | null) {
  const ids = selected.value.map(row => row.id)
  if (!ids.length) return
  if (action === 'generate') {
    try {
      await ElMessageBox.confirm(`给选中的 ${ids.length} 家公司的联系人生成开发信？`, '批量生成开发信', { type: 'warning', confirmButtonText: '生成', cancelButtonText: '取消' })
    } catch {
      return
    }
  }
  bulkBusy.value = true
  try {
    const result = await leadBulkAction(ids, action, ownerId)
    ElMessage({ type: result.count ? 'success' : 'warning', message: result.message, duration: 6000, showClose: true })
    assignForm.visible = false
    tableRef.value?.clearSelection()
    void list.load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    bulkBusy.value = false
  }
}

// ---- 导入 ----
const myOwnerId = computed(() => {
  const id = authStore.user?.employee?.id ? String(authStore.user.employee.id) : ''
  return options.value?.owners.some(item => item.value === id) ? id : ''
})
const importVisible = ref(false)
const importFileName = ref('')

function onImported(batch: ImportBatchDetail) {
  importFileName.value = batch.file_name
  filters.import_batch = batch.id
  list.search()
}

function clearImportFilter() {
  filters.import_batch = ''
  importFileName.value = ''
  list.search()
}

function resetFilters() {
  importFileName.value = ''
  list.reset()
}

function generateStepLabel(row: { generate_status: string; generate_step?: string }) {
  if (row.generate_status === 'PENDING') return '排队中'
  return row.generate_step === 'RESEARCH' ? '背调中' : '生成中'
}

function letterTag(stage: string) {
  return ({ QUEUED: 'info', RESEARCHING: 'info', GENERATING: 'info', GENERATED: 'primary', SENT: 'warning', REPLIED: 'success', NO_EMAIL: 'danger' } as Record<string, string>)[stage] || 'info'
}

function gradeTag(grade: string) {
  return ({ A: 'success', B: 'primary', C: 'warning', D: 'info', E: 'info', EXCLUDE: 'danger' } as Record<string, string>)[grade] || 'info'
}

function openCreate() {
  Object.assign(form, { name: '', website_url: '', country_code: '', company_type: '', notes: '', full_name: '', title: '', email: '' })
  createVisible.value = true
}

async function submitCreate() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写公司名称')
    return
  }
  saving.value = true
  try {
    const contact = form.full_name.trim() || form.email.trim()
      ? { full_name: form.full_name, title: form.title, email: form.email }
      : undefined
    await createLeadCompany({
      name: form.name, website_url: form.website_url, country_code: form.country_code,
      company_type: form.company_type || undefined, notes: form.notes, contact,
    })
    ElMessage.success('已新建客户')
    createVisible.value = false
    list.search()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  if (!canView.value) return
  await Promise.all([
    fetchLeadCompanyOptions().then(value => { options.value = value }).catch(() => undefined),
    list.load(),
  ])
  const open = route.query.open
  if (typeof open === 'string' && open) void openDetail({ id: open })
})

const SOCIAL_NAMES: Record<string, string> = { linkedin: '领英', facebook: 'Facebook', instagram: 'Instagram' }
function siteHref(url: string) {
  return /^https?:\/\//i.test(url) ? url : `https://${url}`
}
</script>

<template>
  <section class="outreach-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看客户" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>客户列表</h1></div>
          <div class="heading-actions">
            <el-button v-if="canCreate" class="erp-button-motion" :icon="Upload" @click="importVisible = true">导入名单</el-button>
            <el-button v-if="canCreate" class="erp-button-motion" type="primary" :icon="Plus" @click="openCreate">新建线索</el-button>
          </div>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索公司名 / 域名 / 联系人邮箱" @keyup.enter="list.search" />
          <el-select v-model="filters.grade" clearable placeholder="等级：全部"><el-option label="未分级" value="NONE" /><el-option v-for="item in options?.grades" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.verify_status" clearable placeholder="核验：全部"><el-option label="未核验" value="NONE" /><el-option v-for="item in options?.verify_statuses" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.company_type" clearable placeholder="类型：全部"><el-option v-for="item in options?.company_types" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.letter_stage" clearable placeholder="开发信：全部"><el-option v-for="item in options?.letter_stages" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.status" clearable placeholder="状态：全部"><el-option v-for="item in options?.statuses" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.owner" clearable filterable placeholder="负责人：全部"><el-option label="我负责的" value="me" /><el-option label="没有负责人" value="none" /><el-option v-for="item in options?.owners" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.source_channel" clearable placeholder="来源：全部"><el-option v-for="item in options?.source_channels" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-input v-model="filters.country_code" class="country" clearable maxlength="2" placeholder="国家代码，如 DE" @keyup.enter="list.search" />
          <el-select v-model="filters.ordering" placeholder="排序：最新"><el-option label="排序：最新" value="" /><el-option label="排序：评分高到低" value="score" /></el-select>
          <el-tag v-if="filters.developed === 'false'" closable @close="filters.developed = ''; list.search()">未写开发信</el-tag>
          <el-tag v-if="filters.import_batch" closable @close="clearImportFilter">导入：{{ importFileName || '指定批次' }}</el-tag>
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="resetFilters">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar">
          <div class="bulk-bar">
            <span>共 {{ total }} 家</span>
            <template v-if="selected.length">
              <span class="selected">已选 {{ selected.length }}</span>
              <el-button v-if="canChange" size="small" :loading="bulkBusy" @click="bulk('verify')">重新核验</el-button>
              <el-button v-if="canChange" size="small" :disabled="bulkBusy" @click="assignForm.visible = true">改负责人</el-button>
              <el-button v-if="canGenerate" size="small" type="primary" :loading="bulkBusy" @click="bulk('generate')">生成开发信</el-button>
            </template>
          </div>
          <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="list.load">刷新</el-button>
        </div>
        <div class="erp-list-table-frame">
          <el-table ref="tableRef" v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="还没有客户" @selection-change="(value: LeadCompany[]) => (selected = value)">
            <el-table-column type="selection" width="42" />
            <el-table-column label="公司" min-width="220" show-overflow-tooltip><template #default="{ row }"><button class="code-link" @click="openDetail(row)">{{ row.name }}</button></template></el-table-column>
            <el-table-column label="官网域名" min-width="170" show-overflow-tooltip><template #default="{ row }">{{ row.website_domain || '—' }}</template></el-table-column>
            <el-table-column label="国家" width="80"><template #default="{ row }">{{ row.country_code || '—' }}</template></el-table-column>
            <el-table-column label="类型" min-width="110" prop="company_type_label" />
            <el-table-column label="等级" width="90">
              <template #default="{ row }">
                <el-tag v-if="row.grade" size="small" :type="gradeTag(row.grade)">{{ row.grade_label }}</el-tag><span v-else class="muted">—</span>
                <span v-if="row.grade_source === 'MANUAL'" class="manual">人工</span>
              </template>
            </el-table-column>
            <el-table-column label="评分" width="96" align="right">
              <template #default="{ row }">
                <span v-if="row.score !== null" class="score-cell"><strong>{{ row.score }}</strong><small>/{{ row.score_max }}</small></span>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
            <el-table-column label="核验" width="100">
              <template #default="{ row }">
                <span v-if="!row.verify_status" class="muted">未核验</span>
                <el-tooltip v-else-if="row.verify_error" :content="row.verify_error" placement="top"><span class="verify-warn">{{ row.verify_status_label }}</span></el-tooltip>
                <span v-else>{{ row.verify_status_label }}</span>
              </template>
            </el-table-column>
            <el-table-column label="开发信" min-width="120">
              <template #default="{ row }">
                <span v-if="!row.letter_stage" class="muted">未生成</span>
                <el-tooltip v-else-if="row.letter_stage === 'FAILED' && row.letter_error" :content="row.letter_error" placement="top"><el-tag type="danger" size="small" class="help">{{ row.letter_stage_label }}</el-tag></el-tooltip>
                <el-tag v-else :type="letterTag(row.letter_stage)" size="small">{{ row.letter_stage_label }}</el-tag>
                <a v-if="row.letter_stage === 'NO_EMAIL' && row.contact_form_url" :href="row.contact_form_url" target="_blank" rel="noopener noreferrer" class="form-link">联系表单</a>
              </template>
            </el-table-column>
            <el-table-column label="状态" min-width="100" prop="status_label" />
            <el-table-column label="联系人" width="80" align="right" prop="contact_count" />
            <el-table-column label="来源" min-width="130" show-overflow-tooltip><template #default="{ row }">{{ row.source_channel_name || '—' }}</template></el-table-column>
            <el-table-column label="负责人" min-width="100"><template #default="{ row }">{{ row.owner?.display_name || '—' }}</template></el-table-column>
            <el-table-column label="创建时间" min-width="170"><template #default="{ row }">{{ outreachDate(row.created_at) }}</template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>

      <AppWindowDialog v-model="detailVisible" :title="detail?.name || '客户'" :width="760">
        <div v-loading="detailLoading">
          <template v-if="detail">
            <el-descriptions :column="2" border>
              <el-descriptions-item label="官网" :span="2">
                <span class="site-links">
                  <a v-if="detail.website_url" :href="siteHref(detail.website_url)" target="_blank" rel="noopener noreferrer">{{ detail.website_url }}</a>
                  <span v-else>—</span>
                  <template v-for="(item, key) in detail.social_links" :key="key">
                    <a v-if="item" :href="item.url" target="_blank" rel="noopener noreferrer" class="social">{{ SOCIAL_NAMES[key] }}</a>
                    <el-tag v-if="item && item.source === 'AI 搜索'" size="small" type="warning" effect="plain">待核对</el-tag>
                  </template>
                </span>
              </el-descriptions-item>
              <el-descriptions-item label="国家">{{ detail.country_code || '—' }}</el-descriptions-item>
              <el-descriptions-item label="类型">{{ detail.company_type_label }}</el-descriptions-item>
              <el-descriptions-item label="等级">
                <el-tag v-if="detail.grade" size="small" :type="gradeTag(detail.grade)">{{ detail.grade_label }}</el-tag><span v-else>—</span>
                <span v-if="detail.grade_source" class="muted"> · {{ gradeSourceLabel[detail.grade_source] }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="状态">{{ detail.status_label }}</el-descriptions-item>
              <el-descriptions-item label="负责人">{{ detail.owner?.display_name || '—' }}</el-descriptions-item>
              <el-descriptions-item label="来源">{{ detail.import_file_name || '手工新建' }}</el-descriptions-item>
              <el-descriptions-item v-if="detail.product_categories?.length" label="产品" :span="2">{{ detail.product_categories.join('、') }}</el-descriptions-item>
              <el-descriptions-item label="备注" :span="2"><span class="pre">{{ detail.notes || '—' }}</span></el-descriptions-item>
            </el-descriptions>

            <h3 class="section-title">
              官网核验
              <span class="title-actions">
                <el-button v-if="canChange" size="small" :loading="verifyBusy || verifying" @click="reverify">{{ verifying ? detail.verify_status_label : '重新核验' }}</el-button>
                <el-button v-if="canChange" size="small" :disabled="verifyBusy" @click="openGrade">人工定级</el-button>
                <el-button v-if="canAssist" size="small" type="primary" plain
                           @click="router.push({ name: 'outreach-assistant', query: { scenario: 'research', company: detail.id } })">AI 背调</el-button>
                <el-button v-if="canFindSimilar" size="small" @click="router.push({ name: 'outreach-search', query: { similar: detail.id } })">找同类</el-button>
              </span>
            </h3>
            <el-descriptions v-if="detail.verify_status || detail.grade_reason" class="verify-desc" :column="2" border size="small">
              <el-descriptions-item label="核验状态">{{ detail.verify_status_label || '未核验' }}</el-descriptions-item>
              <el-descriptions-item label="核验时间">{{ outreachDate(detail.verified_at) }}</el-descriptions-item>
              <el-descriptions-item v-if="detail.verify_error" label="问题" :span="2"><span class="verify-warn">{{ detail.verify_error }}</span></el-descriptions-item>
              <el-descriptions-item label="分级理由" :span="2"><span class="pre">{{ detail.grade_reason || '—' }}</span></el-descriptions-item>
              <template v-if="detail.verify_result?.suggested_grade">
                <el-descriptions-item label="系统建议">{{ detail.verify_result.suggested_grade }}（{{ gradeSourceLabel[detail.verify_result.method || ''] || '—' }}）</el-descriptions-item>
                <el-descriptions-item label="卖户外家具">{{ yesNo[detail.verify_result.sells_outdoor_furniture || ''] || '—' }}</el-descriptions-item>
                <el-descriptions-item v-if="detail.verify_result.scale_signals?.length" label="规模" :span="2">{{ detail.verify_result.scale_signals.join('；') }}</el-descriptions-item>
              </template>
              <el-descriptions-item v-if="detail.verify_result?.pages?.length" label="读取页面" :span="2">
                <div v-for="item in detail.verify_result.pages" :key="item.ref" class="page-line">
                  <span class="ref">{{ item.ref }}</span>
                  <a :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.title || item.url }}</a>
                </div>
              </el-descriptions-item>
            </el-descriptions>
            <p v-else class="muted">未核验</p>
            <template v-if="detail.verify_result?.score">
              <h3 class="section-title">
                评分
                <span class="score-head"><strong>{{ detail.verify_result.score.total }}</strong> / {{ detail.verify_result.score.assessed_max }}
                  <el-tag v-if="detail.verify_result.score.band" size="small" effect="plain">{{ detail.verify_result.score.band }}</el-tag></span>
              </h3>
              <div class="score-dims">
                <div v-for="dim in detail.verify_result.score.dims" :key="dim.key" class="score-dim" :class="{ unknown: dim.points === null }">
                  <span class="dim-label">{{ dim.label }}</span>
                  <span class="dim-bar"><i :style="{ width: dim.points === null ? '0%' : `${(dim.points / dim.weight) * 100}%` }" /></span>
                  <span class="dim-points">{{ dim.points === null ? (dim.key === 'credit' ? '待补充' : '证据不足') : dim.points }}<small>/{{ dim.weight }}</small></span>
                  <span class="dim-reason">{{ dim.reason }}<span v-for="ref in dim.evidence_ids" :key="ref" class="ref">{{ ref }}</span></span>
                </div>
              </div>
            </template>
            <h3 class="section-title">联系人
              <el-button v-if="canChange && detail.website_domain && options?.contact_finders?.length" size="small" @click="finderVisible = true">查联系人</el-button>
            </h3>
            <el-table :data="detail.contacts" empty-text="还没有联系人" size="small">
              <el-table-column label="姓名" prop="full_name" min-width="100" />
              <el-table-column label="职位" prop="title" min-width="100" />
              <el-table-column label="邮箱" prop="email" min-width="180" show-overflow-tooltip />
              <el-table-column label="邮箱状态" width="130">
                <template #default="{ row }">
                  <el-tooltip v-if="row.email_check_detail" :content="row.email_check_detail" placement="top"><span :class="{ 'verify-warn': row.email_status === 'INVALID' }">{{ row.email_status_label }}</span></el-tooltip>
                  <span v-else>{{ row.email_status_label }}</span>
                  <el-tag v-if="row.is_generic_email" size="small" type="info" class="generic">通用</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="开发信" min-width="150">
                <template #default="{ row }">
                  <el-button v-if="row.sequence" link type="primary" @click="openSequence(row.sequence.id)">{{ row.sequence.status_label }}</el-button>
                  <el-button v-if="canGenerate && row.email && detail.grade !== 'EXCLUDE' && (!row.sequence || ['COMPLETED', 'STOPPED'].includes(row.sequence.status)) && !['PENDING', 'RUNNING'].includes(row.generate_status)"
                    link type="primary" :loading="generatingId === row.id" :disabled="!!generatingId" @click="generate(row)">生成开发信</el-button>
                  <span v-if="['PENDING', 'RUNNING'].includes(row.generate_status)" class="muted">{{ generateStepLabel(row) }}</span>
                  <el-tooltip v-else-if="row.generate_status === 'FAILED'" :content="row.generate_error" placement="top"><span class="verify-warn">生成失败</span></el-tooltip>
                  <span v-if="!row.sequence && !(canGenerate && row.email)" class="muted">—</span>
                </template>
              </el-table-column>
            </el-table>
            <p v-if="generatingId" class="generating">AI 正在研究这家公司并填写开发信，大约需要半分钟到一分钟，请不要关闭…</p>
            <h3 class="section-title">收到的邮件</h3>
            <InboundHistory :company-id="detail.id" />
          </template>
        </div>
      </AppWindowDialog>

      <ContactFinderDialog v-if="detail" v-model="finderVisible" :company-id="detail.id" :company-name="detail.name"
        @added="reloadDetail" />

      <AppWindowDialog v-model="gradeForm.visible" title="人工定级" :width="460">
        <el-form label-width="60px" @submit.prevent>
          <el-form-item label="等级" required><el-select v-model="gradeForm.grade"><el-option v-for="item in options?.grades" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
          <el-form-item label="理由" required><el-input v-model="gradeForm.reason" type="textarea" :rows="3" maxlength="1000" /></el-form-item>
        </el-form>
        <template #footer>
          <el-button v-if="detail?.grade_source === 'MANUAL'" :loading="verifyBusy" @click="saveGrade(true)">交回系统</el-button>
          <el-button @click="gradeForm.visible = false">取消</el-button>
          <el-button type="primary" :loading="verifyBusy" @click="saveGrade()">保存</el-button>
        </template>
      </AppWindowDialog>

      <AppWindowDialog v-model="assignForm.visible" title="改负责人" :width="420">
        <el-select v-model="assignForm.ownerId" clearable filterable placeholder="没有负责人" style="width: 100%">
          <el-option v-for="item in options?.owners" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <template #footer>
          <el-button @click="assignForm.visible = false">取消</el-button>
          <el-button type="primary" :loading="bulkBusy" @click="bulk('assign', assignForm.ownerId || null)">保存（{{ selected.length }} 家）</el-button>
        </template>
      </AppWindowDialog>

      <LeadImportDialog v-model="importVisible" :owners="options?.owners ?? []" :default-owner-id="myOwnerId" @imported="onImported" />

      <AppWindowDialog v-model="createVisible" title="新建客户" :width="560">
        <el-form label-width="90px" @submit.prevent>
          <el-form-item label="公司名称" required><el-input v-model="form.name" maxlength="250" /></el-form-item>
          <el-form-item label="官网"><el-input v-model="form.website_url" placeholder="https://www.example.com" /></el-form-item>
          <el-form-item label="国家代码"><el-input v-model="form.country_code" maxlength="2" placeholder="两位字母，如 DE" /></el-form-item>
          <el-form-item label="公司类型"><el-select v-model="form.company_type" clearable placeholder="不确定可不选"><el-option v-for="item in options?.company_types" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
          <el-form-item label="联系人"><el-input v-model="form.full_name" placeholder="姓名" /></el-form-item>
          <el-form-item label="职位"><el-input v-model="form.title" placeholder="如 Purchasing Manager" /></el-form-item>
          <el-form-item label="邮箱"><el-input v-model="form.email" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.notes" type="textarea" :rows="2" /></el-form-item>
        </el-form>
        <template #footer><el-button @click="createVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="submitCreate">保存</el-button></template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.erp-glass-list {
  .page-heading { justify-content: space-between; }
  .heading-actions { display: flex; gap: 8px; }
  .bulk-bar { display: flex; align-items: center; gap: 10px; }
  .form-link { margin-left: 6px; font-size: 12px; }
  .bulk-bar .selected { color: var(--el-color-primary); }
  .manual { margin-left: 4px; font-size: 11px; color: var(--erp-color-text-secondary); }
  .filter-panel > :deep(.el-input) { width: 286px; }
  .filter-panel > :deep(.el-input.country) { width: 160px; }
  .filter-panel > :deep(.el-select) { width: 150px; }
  .table-toolbar { justify-content: space-between; font-size: 12px; }
  .code-link { padding: 0; border: 0; color: var(--erp-table-text); background: none; cursor: pointer; font: inherit; font-weight: 600; text-align: left; }
  .code-link:hover { text-decoration: underline; }
}
.section-title { margin: 20px 0 10px; font-size: 15px; }
.generating { margin: 10px 0 0; font-size: 13px; color: var(--el-color-primary); }
.muted { color: var(--erp-color-text-secondary); }
.section-title { display: flex; align-items: center; justify-content: space-between; }
.title-actions { display: flex; gap: 6px; font-weight: normal; }
.verify-warn { color: #b45309; border-bottom: 1px dashed currentColor; cursor: help; }
.help { cursor: help; }
.pre { white-space: pre-wrap; }
.page-line { display: flex; gap: 8px; line-height: 1.8; }
.page-line .ref { color: var(--erp-color-text-secondary); font-size: 12px; }
.generic { margin-left: 4px; }
.verify-desc :deep(.el-descriptions__label) { width: 84px; white-space: nowrap; }
.score-cell { strong { font-size: 14px; } small { color: var(--erp-color-text-muted); } }
.score-head { margin-left: 10px; font-size: 13px; font-weight: 400; strong { font-size: 18px; } .el-tag { margin-left: 6px; } }
.score-dims { display: flex; flex-direction: column; gap: 8px; margin-bottom: 8px; }
.score-dim { display: grid; grid-template-columns: 120px 120px 64px minmax(0, 1fr); align-items: center; gap: 10px; font-size: 13px; }
.score-dim.unknown { color: var(--erp-color-text-muted); }
.dim-bar { height: 6px; border-radius: 999px; background: var(--erp-color-subtle); overflow: hidden; i { display: block; height: 100%; border-radius: 999px; background: var(--erp-color-brand); } }
.dim-points { text-align: right; font-weight: 600; small { color: var(--erp-color-text-muted); font-weight: 400; } }
.score-dim.unknown .dim-points { font-weight: 400; font-size: 12px; }
.dim-reason { color: var(--erp-color-text-secondary); font-size: 12px; line-height: 18px; .ref { margin-left: 4px; } }
.site-links { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.site-links .social { font-weight: 500; }
</style>
