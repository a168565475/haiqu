<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, Check } from '@element-plus/icons-vue'
import { fetchReturnSources, fetchReturnTasks, registerMaterialReturn } from '@/api/materialReturns'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { returnSections, type ReturnReceivingZone, type ReturnRegistration, type ReturnSource, type ReturnTask } from '@/types/materialReturn'
import { createClientUuid } from '@/utils/clientUuid'
import { compactDecimal } from '@/utils/compactDecimal'
import { decimalUnits } from '@/utils/outsourcingQuantities'
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { workbenchErrorMessage } from '@/utils/workbench'
import ReturnSourceColumns from './ReturnSourceColumns.vue'

const router = useRouter()
const taskId = ref('')
const tasks = ref<ReturnTask[]>([])
const searchingTasks = ref(false)
const sources = ref<ReturnSource[]>([])
const etag = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const taskError = ref('')
type ReturnDraftLine = ReturnSource & { quantity: string; zoneKey: string; weight_quantity: string }
const lines = ref<ReturnDraftLine[]>([])
const picker = ref(false)
const section = ref<keyof typeof returnSections>('PROFILE')
const keyword = ref('')
const checked = ref(new Set<string>())
const submitted = ref<{ payload: ReturnRegistration; etag: string }>()
const locked = computed(() => saving.value || Boolean(submitted.value))
const candidates = computed(() => sources.value.filter(row => row.section_code === section.value
  && (row.source_kind === 'REGISTER' || canSelect(row))
  && [row.material_name, row.material_number, row.part_name, row.specification, row.color, row.issue_number, ...(row.source_issue_numbers ?? []), row.zone_name, row.workshop_name, row.product_name]
    .join(' ').includes(keyword.value.trim())))
const selectableRows = computed(() => candidates.value.filter(canSelect))
const allChecked = computed(() => selectableRows.value.length > 0 && selectableRows.value.every(row => checked.value.has(row.source_id)))
let taskQuery = 0

function canSelect(row: ReturnSource) {
  return row.source_kind === 'REGISTER' ? row.available_quantity === null && Boolean(row.receiving_zones?.length)
    : (decimalUnits(row.available_quantity) ?? 0n) > 0n
}
function zoneKey(zone: ReturnReceivingZone) {
  return zone.batch_id ? `${zone.id}/${zone.batch_id}` : zone.id
}
function zoneLabel(zone: ReturnReceivingZone) {
  return `${zone.warehouse_name} / ${zone.zone_name}${zone.batch_label ? ' · ' + zone.batch_label : ''}`
}
function selectedZone(row: ReturnDraftLine) {
  return row.source_kind === 'REGISTER' ? row.receiving_zones?.find(zone => zoneKey(zone) === row.zoneKey) : undefined
}
function requiresWeight(row: ReturnDraftLine) {
  return Boolean(selectedZone(row)?.requires_weight)
}
function selectZone(row: ReturnDraftLine, key: string) {
  row.zoneKey = key
  if (!requiresWeight(row)) row.weight_quantity = ''
}

async function searchTasks(search = '') {
  const query = ++taskQuery
  searchingTasks.value = true
  taskError.value = ''
  try {
    const result = await fetchReturnTasks(search)
    if (query === taskQuery) tasks.value = result
  } catch (cause) {
    if (query === taskQuery) taskError.value = workbenchErrorMessage(cause, '查询生产任务')
  } finally {
    if (query === taskQuery) searchingTasks.value = false
  }
}

async function loadSources() {
  const task = taskId.value
  etag.value = ''
  error.value = ''
  loading.value = true
  try {
    const result = await fetchReturnSources(task)
    if (task !== taskId.value) return
    sources.value = result.rows
    etag.value = result.etag
    const current = new Map(result.rows.map(row => [row.source_id, row]))
    lines.value = lines.value.map(row => {
      const latest = current.get(row.source_id)
      const updated = { ...row, ...(latest ?? { available_quantity: '0', receiving_zones: [], limit_reason: '原领料行已发生变更，请移除后重新选择。' }) }
      if (row.source_kind === 'REGISTER') {
        selectZone(updated, selectedZone(updated) ? row.zoneKey : '')
      }
      return updated
    })
    if (!etag.value) error.value = '没有取得可退数量的版本，请重新读取。'
  } catch (cause) {
    if (task === taskId.value) error.value = workbenchErrorMessage(cause, '读取可退材料')
  } finally {
    if (task === taskId.value) loading.value = false
  }
}
async function changeTask(task: string) {
  if (task === taskId.value) return
  if (lines.value.length) {
    try {
      await ElMessageBox.confirm('切换后会清空这张单已选的材料和退料数量。', '切换生产任务单',
        { confirmButtonText: '切换任务', cancelButtonText: '保留当前任务' })
    } catch (action) {
      if (action === 'cancel' || action === 'close') return
      throw action
    }
  }
  taskId.value = task
  sources.value = []
  lines.value = []
  void loadSources()
}
function openPicker() {
  checked.value = new Set(lines.value.map(row => row.source_id))
  keyword.value = ''
  section.value = sources.value.find(canSelect)?.section_code ?? sources.value.find(row => row.source_kind === 'REGISTER')?.section_code ?? 'PROFILE'
  picker.value = true
}
function select(source: ReturnSource, value: boolean) {
  if (!canSelect(source)) return
  if (value) checked.value.add(source.source_id)
  else checked.value.delete(source.source_id)
}
function completeSelection() {
  const keep = lines.value.filter(row => checked.value.has(row.source_id))
  const previousIds = new Set(keep.map(row => row.source_id))
  lines.value = [...keep, ...sources.value.filter(row => checked.value.has(row.source_id) && !previousIds.has(row.source_id))
    .map(row => ({ ...row, quantity: '', weight_quantity: '', zoneKey: row.receiving_zones?.length === 1 ? zoneKey(row.receiving_zones[0]!) : '' }))]
  picker.value = false
}
function lineError(row: ReturnDraftLine) {
  const quantity = decimalUnits(row.quantity)
  if (quantity == null || quantity <= 0n) return '请填写大于零的数量，最多四位小数。'
  if (row.integer_required && quantity % 10000n !== 0n) return '请填写正整数。'
  if (row.source_kind === 'REGISTER') {
    if (!canSelect(row)) return row.limit_reason || '没有可用的收货库区。'
    if (!selectedZone(row)) return '请选择收货库区。'
    if (requiresWeight(row) && (decimalUnits(row.weight_quantity) ?? 0n) <= 0n) return '请填写大于零的实收重量（kg），最多四位小数。'
    return ''
  }
  if (quantity > (decimalUnits(row.available_quantity) ?? 0n)) return `最多可退 ${compactDecimal(row.available_quantity)} ${row.unit}。`
  return ''
}
async function submit() {
  if (saving.value || !lines.value.length || !etag.value) return
  if (!submitted.value) {
    const invalid = lines.value.find(row => lineError(row))
    if (invalid) {
      error.value = `${invalid.material_name}（${invalid.issue_number}）：${lineError(invalid)}`
      return
    }
    submitted.value = { etag: etag.value, payload: { task_id: taskId.value, request_id: createClientUuid(),
      lines: lines.value.map(row => {
        const zone = selectedZone(row)
        return { source_id: row.source_id, quantity: row.quantity.trim(),
          ...(zone ? { zone_id: zone.id } : {}), ...(zone?.batch_id ? { batch_id: zone.batch_id } : {}),
          ...(zone?.requires_weight ? { weight_quantity: row.weight_quantity.trim() } : {}),
        }
      }) } }
  }
  saving.value = true
  error.value = ''
  try {
    const result = await registerMaterialReturn(submitted.value.payload, submitted.value.etag)
    ElMessage.success(`退料已入库，退料单号 ${result.return_number}。`)
    await router.replace({ name: 'material-returns' })
  } catch (cause) {
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (status && status >= 400 && status < 500) {
      submitted.value = undefined
      const message = workbenchErrorMessage(cause, '登记退料', true)
      if (status === 412 || status === 409) {
        await loadSources()
        error.value = etag.value ? `${message} 已更新可退数量，请核对后再登记。` : `${message} ${error.value}`
      } else {
        error.value = message
      }
    } else {
      error.value = '尚未收到登记结果，请点击「重试登记」核对同一笔退料。'
    }
  } finally {
    saving.value = false
  }
}
onMounted(() => searchTasks())
</script>

<template>
  <section class="material-issue-page erp-glass-form return-form">
    <header class="mi-page-head"><h1>登记退料</h1></header>
    <section class="mi-surface mi-card">
      <h2>基本信息</h2>
      <div class="task-field"><label for="return-task">生产任务单号</label>
        <ElSelect id="return-task" :model-value="taskId" aria-label="生产任务单号" filterable remote :remote-method="searchTasks"
          :loading="searchingTasks" :disabled="locked" placeholder="选择或搜索生产任务单号" @change="changeTask">
          <ElOption v-for="task in tasks" :key="task.id" :label="task.task_number" :value="task.id" />
        </ElSelect>
      </div>
      <ElAlert v-if="taskError" type="error" :closable="false"><span>{{ taskError }}</span> <ElButton link @click="searchTasks()">重试</ElButton></ElAlert>
    </section>
    <section class="mi-surface partition" v-loading="loading">
      <header class="mi-section-title"><h2>退料明细</h2><ElButton :disabled="!taskId || !etag || locked" @click="openPicker">＋ 添加退料材料</ElButton></header>
      <div @keydown.down="focusTableInputBelow">
        <ElTable :data="lines" class="erp-table-editor" row-key="source_id" border :empty-text="taskId ? '请选择本次退料的材料或半成品' : '请先选择生产任务单'">
          <ReturnSourceColumns :has-number="lines.some(line => line.material_number)" quantities show-section :show-processing="lines.some(line => line.line_type === 'SEMI')" :has-registration="lines.some(line => line.source_kind === 'REGISTER')">
            <template #receiving-zone="{ row }">
              <ElSelect :model-value="row.zoneKey" :aria-label="`${row.material_name}收货库区`" :disabled="locked || !row.receiving_zones?.length"
                :placeholder="row.receiving_zones?.length ? '选择收货库区' : '无可用收货库区'" @update:model-value="selectZone(row, $event)">
                <ElOption v-for="zone in row.receiving_zones" :key="zoneKey(zone)" :value="zoneKey(zone)" :label="zoneLabel(zone)" />
              </ElSelect>
            </template>
          </ReturnSourceColumns>
          <ElTableColumn label="本次退料数量" width="138" fixed="right" align="center"><template #default="{ row }">
            <ElInput v-model="row.quantity" class="quantity-input" :inputmode="row.integer_required ? 'numeric' : 'decimal'" :disabled="locked" :aria-label="`${row.material_name}本次退料数量`" />
          </template></ElTableColumn>
          <ElTableColumn v-if="lines.some(requiresWeight)" label="实收重量（kg）" width="142" fixed="right" align="center"><template #default="{ row }">
            <ElInput v-if="requiresWeight(row)" v-model="row.weight_quantity" class="quantity-input" inputmode="decimal" :disabled="locked" :aria-label="`${row.material_name}实收重量`" />
          </template></ElTableColumn>
          <ElTableColumn label="操作" width="68" fixed="right" align="center"><template #default="{ row }"><ElButton link type="danger" :disabled="locked" @click="lines = lines.filter(line => line.source_id !== row.source_id)">移除</ElButton></template></ElTableColumn>
        </ElTable>
      </div>
    </section>
    <ElAlert v-if="error" type="error" :closable="false" role="alert"><span>{{ error }}</span> <ElButton v-if="taskId && !etag" link :disabled="loading" @click="loadSources">重新读取</ElButton></ElAlert>
    <footer class="mi-surface form-footer">
      <b>共 {{ lines.length }} 项</b>
      <div><ElButton :icon="ArrowLeft" :disabled="saving" @click="router.push({ name: 'material-returns' })">返回记录</ElButton>
        <ElButton type="primary" :icon="Check" :loading="saving" :disabled="!lines.length || !etag || loading" @click="submit">{{ submitted && !saving ? '重试登记' : '确认退料入库' }}</ElButton>
      </div>
    </footer>
    <AppWindowDialog v-model="picker" title="添加退料材料" :width="1680">
      <div class="selector-content">
      <div class="selector-filters">
        <label for="return-section">材料分区</label>
        <ElSelect id="return-section" v-model="section" aria-label="材料分区"><ElOption v-for="(label, code) in returnSections" :key="code" :value="code" :label="label" /></ElSelect>
        <ElInput v-model="keyword" clearable placeholder="搜索规格、领料车间或原领料单号" aria-label="搜索可退材料" />
      </div>
      <ElTable :data="candidates" class="candidate-table" row-key="source_id" max-height="540" border empty-text="当前分区没有符合条件的可退材料"
        :row-class-name="({ row }: { row: ReturnSource }) => checked.has(row.source_id) ? 'is-picked' : ''"
        @row-click="(row: ReturnSource) => select(row, !checked.has(row.source_id))">
        <ElTableColumn width="55" align="center" fixed="left">
          <template #header><ElCheckbox :model-value="allChecked" :disabled="!selectableRows.length" aria-label="全选当前分区材料" @change="(value: boolean | string | number) => selectableRows.forEach(row => select(row, Boolean(value)))" @click.stop /></template>
          <template #default="{ row }"><ElCheckbox :model-value="checked.has(row.source_id)" :disabled="!canSelect(row)" :aria-label="`选择${row.material_name}`" @change="(value: boolean | string | number) => select(row, Boolean(value))" @click.stop /></template>
        </ElTableColumn>
        <ReturnSourceColumns :has-number="candidates.some(row => row.material_number)" quantities :show-processing="section === 'SEMI'" :has-registration="candidates.some(row => row.source_kind === 'REGISTER')">
          <template #receiving-zone="{ row }">
            <span v-if="!canSelect(row)">{{ row.limit_reason || '无可用收货库区' }}</span>
            <span v-else-if="row.receiving_zones.length === 1">{{ zoneLabel(row.receiving_zones[0]) }}</span>
            <span v-else>加入后选择库区</span>
          </template>
        </ReturnSourceColumns>
      </ElTable>
      </div>
      <template #footer><span>已选 {{ checked.size }} 项</span><ElButton type="primary" @click="completeSelection">加入本次退料</ElButton></template>
    </AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
@use '@/styles/materialIssue';
@use '@/styles/materialIssueTables';
@use '@/styles/theme/detail' as detail;
.return-form { height: auto; display: grid; gap: 14px; overflow: visible; background: transparent; }
.return-form .mi-surface { @include detail.surface; }
.task-field, .form-footer { display: flex; align-items: center; gap: 14px; }
.task-field label { font-size: 14px; }
.task-field .el-select { width: min(310px, 65%); }
.partition { min-width: 0; overflow: hidden; }
.mi-section-title h2 { margin: 0; font-size: 16px; }
.selector-filters { flex-wrap: wrap; }
.form-footer { justify-content: space-between; padding: 12px 16px; font-size: 14px; }
</style>
