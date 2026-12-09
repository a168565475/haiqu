<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus, Refresh } from '@element-plus/icons-vue'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { createTemplateSet, fetchTemplateSets, outreachErrorMessage } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { TemplateSetSummary, TemplateStatus } from '@/types/outreach'
import { formatDayOffsets, parseDayOffsets, templateStatusLabel, templateStatusType } from './templateDisplay'

const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_templateset'))
const canCreate = computed(() => authStore.hasPermission('outreach.add_templateset'))

const loading = ref(false)
const errorMessage = ref('')
const rows = ref<TemplateSetSummary[]>([])
const createVisible = ref(false)
const creating = ref(false)
const form = reactive({ version: '', name: '', days: '0, 3, 8, 14, 22', notes: '' })

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    rows.value = (await fetchTemplateSets()).data
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  const today = new Date()
  form.version = `v${today.getFullYear()}${String(today.getMonth() + 1).padStart(2, '0')}${String(today.getDate()).padStart(2, '0')}`
  form.name = ''
  form.days = '0, 3, 8, 14, 22'
  form.notes = ''
  createVisible.value = true
}

async function create() {
  const days = parseDayOffsets(form.days)
  if (!form.version.trim() || !form.name.trim()) { ElMessage.warning('请填写版本号和名称'); return }
  if (!days) { ElMessage.warning('发送间隔请填整数天，用逗号隔开，例如 0, 3, 8'); return }
  creating.value = true
  try {
    const result = await createTemplateSet({ version: form.version.trim(), name: form.name.trim(), day_offsets: days, notes: form.notes })
    createVisible.value = false
    await router.push({ name: 'outreach-template-editor', params: { id: result.data.id } })
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    creating.value = false
  }
}

function open(row: TemplateSetSummary) {
  void router.push({ name: 'outreach-template-editor', params: { id: row.id } })
}

const statusLabel = (status: TemplateStatus) => templateStatusLabel[status]

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page template-list erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看开发信模板" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>开发信模板</h1><p>客户审定的原文，AI 只往里填空。审定后锁定；同时只启用一套</p></div>
          <div class="actions">
            <el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
            <el-button v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">新建版本</el-button>
          </div>
        </header>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" :data="rows" row-key="id" empty-text="还没有模板" @row-click="open">
            <el-table-column label="版本" min-width="120">
              <template #default="{ row }"><el-button link type="primary" @click.stop="open(row)">{{ row.version }}</el-button></template>
            </el-table-column>
            <el-table-column label="名称" min-width="240">
              <template #default="{ row }">{{ row.name }} <el-tag v-if="row.is_sample" size="small" type="warning" effect="plain">示例</el-tag></template>
            </el-table-column>
            <el-table-column label="封数 · 发送日" min-width="200">
              <template #default="{ row }">{{ row.day_offsets.length }} 封 · {{ formatDayOffsets(row.day_offsets) }}</template>
            </el-table-column>
            <el-table-column label="语言" min-width="120">
              <template #default="{ row }">{{ row.languages.join('、') || '—' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }"><el-tag :type="templateStatusType[row.status as TemplateStatus]" effect="light">{{ statusLabel(row.status) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="审定" min-width="180">
              <template #default="{ row }">{{ row.approved_at ? `${row.approved_by_name || '系统'} · ${new Date(row.approved_at).toLocaleDateString()}` : '—' }}</template>
            </el-table-column>
          </el-table>
        </div>
      </section>

      <AppWindowDialog v-model="createVisible" title="新建模板版本" :width="520">
        <el-form label-width="90px" @submit.prevent>
          <el-form-item label="版本号" required><el-input v-model="form.version" placeholder="如 v20261210" maxlength="50" /></el-form-item>
          <el-form-item label="名称" required><el-input v-model="form.name" placeholder="如 五封开发信（客户审定版）" maxlength="150" /></el-form-item>
          <el-form-item label="发送日" required>
            <el-input v-model="form.days" placeholder="0, 3, 8, 14, 22" />
            <p class="hint">每封在第几天发，用逗号隔开；第一个必须是 0，最多 5 封</p>
          </el-form-item>
          <el-form-item label="备注"><el-input v-model="form.notes" type="textarea" :rows="2" /></el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="createVisible = false">取消</el-button>
          <el-button type="primary" :loading="creating" @click="create">创建并编辑</el-button>
        </template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.template-list.erp-glass-list {
  .page-heading { justify-content: space-between; }
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .actions { display: flex; gap: 8px; }
  .hint { margin: 4px 0 0; font-size: 12px; line-height: 18px; color: var(--erp-color-text-secondary); }
  :deep(.el-table__row) { cursor: pointer; }
}
</style>
