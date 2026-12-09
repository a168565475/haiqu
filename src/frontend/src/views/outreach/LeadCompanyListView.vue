<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'

import {
  createLeadCompany, fetchLeadCompanies, fetchLeadCompany, fetchLeadCompanyOptions, generateSequence, outreachDate, outreachErrorMessage,
} from '@/api/outreach'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import InboundHistory from './InboundHistory.vue'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { LeadCompany, LeadCompanyDetail, LeadCompanyOptions, OutreachContact } from '@/types/outreach'

const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_leadcompany'))
const canCreate = computed(() => authStore.hasPermission('outreach.add_leadcompany'))
const list = useOutreachList(fetchLeadCompanies, { q: '', grade: '', status: '', country_code: '' })
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const options = ref<LeadCompanyOptions | null>(null)

const detailVisible = ref(false)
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
    const result = await generateSequence(contact.id)
    ElMessage.success('已生成，去审核')
    openSequence(result.data.id)
  } catch (error) {
    ElMessage({ type: 'error', message: outreachErrorMessage(error), duration: 8000, showClose: true })
  } finally {
    generatingId.value = ''
  }
}

async function openDetail(row: LeadCompany) {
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
    ElMessage.success('已新建线索公司')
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
})
</script>

<template>
  <section class="outreach-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看线索公司" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>线索公司</h1></div>
          <el-button v-if="canCreate" class="erp-button-motion" type="primary" :icon="Plus" @click="openCreate">新建线索</el-button>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索公司名 / 域名 / 联系人邮箱" @keyup.enter="list.search" />
          <el-select v-model="filters.grade" clearable placeholder="等级：全部"><el-option v-for="item in options?.grades" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.status" clearable placeholder="状态：全部"><el-option v-for="item in options?.statuses" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-input v-model="filters.country_code" class="country" clearable maxlength="2" placeholder="国家代码，如 DE" @keyup.enter="list.search" />
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="list.reset">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>共 {{ total }} 家</span><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="list.load">刷新</el-button></div>
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="还没有线索公司">
            <el-table-column label="公司" min-width="220" show-overflow-tooltip><template #default="{ row }"><button class="code-link" @click="openDetail(row)">{{ row.name }}</button></template></el-table-column>
            <el-table-column label="官网域名" min-width="170" show-overflow-tooltip><template #default="{ row }">{{ row.website_domain || '—' }}</template></el-table-column>
            <el-table-column label="国家" width="80"><template #default="{ row }">{{ row.country_code || '—' }}</template></el-table-column>
            <el-table-column label="类型" min-width="110" prop="company_type_label" />
            <el-table-column label="等级" width="90" prop="grade_label" />
            <el-table-column label="状态" min-width="100" prop="status_label" />
            <el-table-column label="联系人" width="80" align="right" prop="contact_count" />
            <el-table-column label="负责人" min-width="100"><template #default="{ row }">{{ row.owner?.display_name || '—' }}</template></el-table-column>
            <el-table-column label="创建时间" min-width="170"><template #default="{ row }">{{ outreachDate(row.created_at) }}</template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>

      <AppWindowDialog v-model="detailVisible" :title="detail?.name || '线索公司'" :width="760">
        <div v-loading="detailLoading">
          <template v-if="detail">
            <el-descriptions :column="2" border>
              <el-descriptions-item label="官网" :span="2">{{ detail.website_url || '—' }}</el-descriptions-item>
              <el-descriptions-item label="国家">{{ detail.country_code || '—' }}</el-descriptions-item>
              <el-descriptions-item label="类型">{{ detail.company_type_label }}</el-descriptions-item>
              <el-descriptions-item label="等级">{{ detail.grade_label }}</el-descriptions-item>
              <el-descriptions-item label="状态">{{ detail.status_label }}</el-descriptions-item>
              <el-descriptions-item label="备注" :span="2">{{ detail.notes || '—' }}</el-descriptions-item>
            </el-descriptions>
            <h3 class="section-title">联系人</h3>
            <el-table :data="detail.contacts" empty-text="还没有联系人" size="small">
              <el-table-column label="姓名" prop="full_name" min-width="100" />
              <el-table-column label="职位" prop="title" min-width="100" />
              <el-table-column label="邮箱" prop="email" min-width="180" show-overflow-tooltip />
              <el-table-column label="邮箱状态" prop="email_status_label" width="90" />
              <el-table-column label="开发信" min-width="150">
                <template #default="{ row }">
                  <el-button v-if="row.sequence" link type="primary" @click="openSequence(row.sequence.id)">{{ row.sequence.status_label }}</el-button>
                  <el-button v-if="canGenerate && row.email && (!row.sequence || ['COMPLETED', 'STOPPED'].includes(row.sequence.status))"
                    link type="primary" :loading="generatingId === row.id" :disabled="!!generatingId" @click="generate(row)">生成开发信</el-button>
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

      <AppWindowDialog v-model="createVisible" title="新建线索公司" :width="560">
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
</style>
