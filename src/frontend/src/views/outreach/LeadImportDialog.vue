<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Download, Upload } from '@element-plus/icons-vue'

import { downloadImportTemplate, importAction, outreachErrorMessage, updateImport, uploadImport } from '@/api/outreach'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import type { ImportBatchDetail, ImportGroup, OutreachChoice } from '@/types/outreach'

const props = defineProps<{ owners: OutreachChoice[]; defaultOwnerId?: string }>()
const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ imported: [batch: ImportBatchDetail] }>()

const ownerId = ref('')
const file = ref<File | null>(null)
const batch = ref<ImportBatchDetail | null>(null)
const etag = ref('')
const busy = ref(false)
const groupFilter = ref('ALL')

watch(visible, open => {
  if (!open) return
  ownerId.value = props.defaultOwnerId || ''
  file.value = null
  batch.value = null
  etag.value = ''
  groupFilter.value = 'ALL'
})

const counts = computed(() => batch.value?.analysis.counts ?? {})
const rows = computed(() => batch.value?.analysis.rows ?? [])
const problemRows = computed(() => rows.value.filter(row => row.problems.length || row.warnings.length))
const imported = computed(() => batch.value?.status === 'IMPORTED')
const groups = computed(() => {
  const all = batch.value?.analysis.groups ?? []
  if (groupFilter.value === 'ALL') return all
  return all.filter(group => group.match_kind === groupFilter.value)
})
const matchLabel: Record<string, string> = { NEW: '新公司', DOMAIN: '已有（域名相同）', SUSPECT: '疑似重复', TAKEN: '已有，归其他人负责' }
const columnOptions = computed(() => (batch.value?.headers ?? []).map((label, index) => ({ value: index, label: label || `第 ${index + 1} 列` })))

function pickFile(uploadFile: { raw?: File }) {
  file.value = uploadFile.raw ?? null
}

async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
  busy.value = true
  try {
    return await work()
  } catch (error) {
    ElMessage({ type: 'error', message: outreachErrorMessage(error), duration: 8000, showClose: true })
    return undefined
  } finally {
    busy.value = false
  }
}

async function upload() {
  if (!file.value) {
    ElMessage.warning('请选择文件')
    return
  }
  const result = await run(() => uploadImport(file.value as File, ownerId.value || undefined))
  if (result) {
    batch.value = result.data
    etag.value = result.etag || ''
  }
}

async function save(payload: Parameters<typeof updateImport>[1]) {
  if (!batch.value) return
  const result = await run(() => updateImport(batch.value!.id, payload, etag.value))
  if (result) {
    batch.value = result.data
    etag.value = result.etag || ''
  }
}

function changeMapping(field: string, column: number | null | undefined) {
  void save({ mapping: { ...batch.value?.mapping, [field]: column ?? null } })
}

function decide(group: ImportGroup, decision: string) {
  void save({ decisions: { ...batch.value?.decisions, [String(group.index)]: decision } })
}

function changeSource(value: string) {
  void save({ source_channel_id: value || null })
}

function changeOwner(value: string) {
  if (value) void save({ owner_id: value })
}

async function confirm() {
  if (!batch.value) return
  const result = await run(() => importAction(batch.value!.id, 'confirm', etag.value))
  if (result) {
    batch.value = result.data
    etag.value = result.etag || ''
    ElMessage.success('已导入')
    emit('imported', result.data)
  }
}

async function cancel() {
  if (batch.value && !imported.value) {
    await run(() => importAction(batch.value!.id, 'cancel', etag.value))
  }
  visible.value = false
}

async function template() {
  await run(downloadImportTemplate)
}
</script>

<template>
  <AppWindowDialog v-model="visible" title="导入名单" :width="1080">
    <div v-loading="busy">
      <el-form v-if="!batch" label-width="90px" @submit.prevent>
        <el-form-item label="负责人">
          <el-select v-model="ownerId" clearable filterable placeholder="没有负责人" style="width: 260px">
            <el-option v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="文件" required>
          <el-upload :auto-upload="false" :limit="1" accept=".xlsx,.csv" :show-file-list="true" :on-change="pickFile" :on-remove="() => (file = null)">
            <el-button :icon="Upload">选择 Excel / CSV</el-button>
          </el-upload>
        </el-form-item>
        <el-form-item label="模板"><el-button link type="primary" :icon="Download" @click="template">下载模板</el-button></el-form-item>
      </el-form>

      <template v-else>
        <el-descriptions :column="5" border size="small">
          <el-descriptions-item label="文件">{{ batch.file_name }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ batch.status_label }}</el-descriptions-item>
          <el-descriptions-item label="负责人">
            <el-select v-if="!imported" :model-value="batch.owner_id || ''" size="small" filterable placeholder="没有负责人" style="width: 150px" @change="changeOwner">
              <el-option v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
            <span v-else>{{ batch.owner_name || '—' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="来源">
            <el-select v-if="!imported" :model-value="batch.source_channel_id || ''" size="small" clearable placeholder="未指定" style="width: 130px" @change="changeSource">
              <el-option v-for="item in batch.source_options" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
            <span v-else>{{ batch.source_options.find(item => item.value === batch?.source_channel_id)?.label || '—' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="行数">{{ counts.rows ?? 0 }}</el-descriptions-item>
        </el-descriptions>

        <template v-if="imported">
          <el-result icon="success" title="导入完成">
            <template #sub-title>
              新建公司 {{ batch.result.companies_created ?? 0 }} · 并入已有 {{ batch.result.companies_merged ?? 0 }} ·
              新联系人 {{ batch.result.contacts_created ?? 0 }} · 已有联系人 {{ batch.result.contacts_skipped ?? 0 }} · 跳过公司 {{ batch.result.companies_skipped ?? 0 }}
            </template>
          </el-result>
        </template>

        <template v-else>
          <h3 class="section-title">列对应</h3>
          <div class="mapping-grid">
            <div v-for="field in batch.fields_info" :key="field.value" class="mapping-item">
              <span :class="{ required: field.required }">{{ field.label }}</span>
              <el-select :model-value="batch.mapping[field.value] ?? undefined" size="small" clearable placeholder="不导入" @change="(value: number | undefined) => changeMapping(field.value, value)">
                <el-option v-for="column in columnOptions" :key="column.value" :label="column.label" :value="column.value" />
              </el-select>
            </div>
          </div>

          <div class="count-bar">
            <el-tag type="success">新公司 {{ counts.new ?? 0 }}</el-tag>
            <el-tag type="info">已有 {{ counts.existing ?? 0 }}</el-tag>
            <el-tag type="warning">疑似重复 {{ counts.suspect ?? 0 }}<template v-if="counts.undecided">（未选 {{ counts.undecided }}）</template></el-tag>
            <el-tag v-if="counts.skipped" type="info">跳过 {{ counts.skipped }}</el-tag>
            <el-tag>新联系人 {{ counts.contacts_new ?? 0 }}</el-tag>
            <el-tag type="info">已有联系人 {{ counts.contacts_existing ?? 0 }}</el-tag>
            <el-tag v-if="counts.problem_rows" type="danger">问题行 {{ counts.problem_rows }}</el-tag>
          </div>

          <h3 class="section-title">
            公司
            <el-radio-group v-model="groupFilter" size="small" class="group-filter">
              <el-radio-button value="ALL">全部</el-radio-button>
              <el-radio-button value="SUSPECT">疑似重复</el-radio-button>
              <el-radio-button value="NEW">新公司</el-radio-button>
              <el-radio-button value="DOMAIN">已有</el-radio-button>
            </el-radio-group>
          </h3>
          <el-table :data="groups" size="small" max-height="300" empty-text="没有可导入的公司">
            <el-table-column label="公司" prop="company_name" min-width="200" show-overflow-tooltip />
            <el-table-column label="域名" min-width="150" show-overflow-tooltip><template #default="{ row }">{{ row.domain || '—' }}</template></el-table-column>
            <el-table-column label="国家" width="70"><template #default="{ row }">{{ row.country_code || '—' }}</template></el-table-column>
            <el-table-column label="行" width="60" align="right"><template #default="{ row }">{{ row.row_indexes.length }}</template></el-table-column>
            <el-table-column label="联系人 新/已有" width="120" align="right"><template #default="{ row }">{{ row.contacts_new }} / {{ row.contacts_existing }}</template></el-table-column>
            <el-table-column label="判断" min-width="180" show-overflow-tooltip>
              <template #default="{ row }">
                <el-tag size="small" :type="row.match_kind === 'NEW' ? 'success' : row.match_kind === 'SUSPECT' ? 'warning' : 'info'">{{ matchLabel[row.match_kind] }}</el-tag>
                <span v-if="row.match_company_name" class="muted"> {{ row.match_company_name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="处理" width="270" fixed="right">
              <template #default="{ row }">
                <el-radio-group v-if="row.match_kind === 'SUSPECT'" :model-value="row.decision" size="small" @change="(value: string | number | boolean | undefined) => decide(row, String(value))">
                  <el-radio-button value="MERGE">并入已有</el-radio-button>
                  <el-radio-button value="NEW">当新公司</el-radio-button>
                  <el-radio-button value="SKIP">跳过</el-radio-button>
                </el-radio-group>
                <el-radio-group v-else :model-value="row.decision === 'SKIP' ? 'SKIP' : 'IMPORT'" size="small" @change="(value: string | number | boolean | undefined) => decide(row, value === 'SKIP' ? 'SKIP' : '')">
                  <el-radio-button value="IMPORT">导入</el-radio-button>
                  <el-radio-button value="SKIP">跳过</el-radio-button>
                </el-radio-group>
              </template>
            </el-table-column>
          </el-table>

          <template v-if="problemRows.length">
            <h3 class="section-title">问题和提醒</h3>
            <el-table :data="problemRows" size="small" max-height="220">
              <el-table-column label="行" width="60"><template #default="{ row }">{{ row.index + 1 }}</template></el-table-column>
              <el-table-column label="公司" prop="company_name" min-width="160" show-overflow-tooltip />
              <el-table-column label="邮箱" prop="email" min-width="180" show-overflow-tooltip />
              <el-table-column label="说明" min-width="320">
                <template #default="{ row }">
                  <span v-for="item in row.problems" :key="item" class="problem">{{ item }}</span>
                  <span v-for="item in row.warnings" :key="item" class="warning">{{ item }}</span>
                </template>
              </el-table-column>
            </el-table>
          </template>
        </template>
      </template>
    </div>
    <template #footer>
      <template v-if="!batch">
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="busy" @click="upload">上传预览</el-button>
      </template>
      <template v-else-if="imported">
        <el-button type="primary" @click="visible = false">完成</el-button>
      </template>
      <template v-else>
        <el-button :disabled="busy" @click="cancel">放弃导入</el-button>
        <el-button type="primary" :loading="busy" :disabled="!batch.analysis.ready" @click="confirm">确认导入</el-button>
      </template>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.section-title { display: flex; align-items: center; gap: 12px; margin: 18px 0 10px; font-size: 15px; }
.mapping-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 8px 16px; }
.mapping-item { display: flex; align-items: center; gap: 8px; }
.mapping-item > span { flex: 0 0 64px; font-size: 13px; }
.mapping-item > span.required::after { content: ' *'; color: var(--el-color-danger); }
.mapping-item :deep(.el-select) { flex: 1; }
.count-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.group-filter { font-weight: normal; }
.muted { color: var(--erp-color-text-secondary); }
.problem, .warning { display: inline-block; margin-right: 10px; font-size: 12px; }
.problem { color: var(--el-color-danger); }
.warning { color: var(--el-color-warning-dark-2, var(--el-color-warning)); }
</style>
