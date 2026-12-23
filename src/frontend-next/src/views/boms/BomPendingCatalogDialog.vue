<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchBomPendingCatalog } from '@/api/boms'
import { fetchMaterialCatalog, materialCatalogError } from '@/api/materialCatalog'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import MaterialSelectionPanel from '@/components/products/MaterialSelectionPanel.vue'
import { bomCatalogCategories } from '@/components/products/materialSelection'
import type { BomCatalogCandidate, BomDetail, BomLineInput, BomPendingCatalogItem } from '@/types/bom'
import type { MaterialCatalog, MaterialSelectionInput } from '@/types/materialCatalog'

const props = defineProps<{
  bom: BomDetail
  lines: Map<string, BomLineInput>
  busy: boolean
}>()
const emit = defineEmits<{
  close: []
  choose: [lineId: string, catalog: MaterialCatalog, selection: MaterialSelectionInput]
  undo: [lineId: string]
  save: []
}>()

// 只改员工看到的提示和筛选项，保留接口对其他客户端的原始说明。
const reasonLabels = new Map([
  ['没有有效候选，请核实原名或补充检索词', '没找到可用档案，请核对品名或换个词搜索'],
  ['需原品名、明确分区、原格规格和单位', '请核对原表上的品名、分区、规格和单位'],
  ['同一写法曾由经办人确认过多个不同档案，请核实用途', '以前同样的写法选过不同档案，请核对用途'],
  ['仍有多个可能档案', '有多个档案可能合适，请确认用哪个'],
  ['没有同名或有效确认别名与规格同时匹配', '没找到品名和规格都对得上的档案，请核对'],
  ['其他分区也有已确认 BOM 使用相近档案，请核对分区和用途', '其他分区也用过相近档案，请核对分区和用途'],
  ['匹配结果与经办人已确认的选档不同，请核对原格', '这次找到的档案和以前确认的不同，请对照原表'],
  ['原表品名与档案的限定不同，不能按泛名或历史别名自动选档', '原表和档案的品名写得不一样，请核对是不是同一种材料'],
  ['存在泛名和更具体的相近档案，请核对品名和用途', '有名字更具体的相近档案，请确认用哪个'],
  ['多个规格选项相符，需核对具体选项', '有多种规格对得上，请确认用哪种'],
  ['未能完整拆分规格，请核实原文和附加要求', '规格没能全部读出，请核对原表和附加要求'],
  ['规格未能唯一核实', '还不能确定规格，请对照原表'],
  ['单位未能唯一核实', '还不能确定计量单位，请对照原表'],
  ['当前可见的已确认使用记录不足两份 BOM', '查到的已确认 BOM 中，不到 2 张用过这个档案，请核对'],
  ['该别名尚未由两张不同任务确认', '确认过这个别名的任务单不到 2 张，请核对'],
  ['请核实原表后选定', '请对照原表，确认用哪个档案'],
  ['缺少完整原格依据，请对照原件核实', '原单元格的信息不全，请打开原表核对'],
  ['原表分区与当前分区不一致，请先核对分区', '原表和这里的分区不同，请先核对分区'],
])

const items = shallowRef<BomPendingCatalogItem[]>([])
const loading = ref(false)
const error = ref('')
const applying = ref('')
const locked = computed(() => props.busy || Boolean(applying.value))
const controller = new AbortController()
const section = ref('')
const reason = ref('')
const keyword = ref('')
const list = ref<HTMLElement>()
const rows = computed(() => items.value.filter(row => props.lines.has(row.line_id)))
const sections = computed(() => [...new Set(rows.value.map(row => row.section))])
const reasons = computed(() => [...new Set(rows.value.map(row => row.reason).filter(Boolean))])
function selected(row: BomPendingCatalogItem) {
  const line = props.lines.get(row.line_id)
  return line?.material_catalog_archived ? null : line?.material_catalog_id
}
const completed = computed(() => rows.value.filter(selected).length)
const visibleRows = computed(() => rows.value.filter(row =>
  (!section.value || row.section === section.value) && (!reason.value || row.reason === reason.value)
  && [row.sheet, row.cell, row.source_name, row.source_specification, row.source_text].join(' ').toLowerCase().includes(keyword.value.trim().toLowerCase()),
))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await fetchBomPendingCatalog(props.bom.id, controller.signal)
    if (controller.signal.aborted) return
    const ids = new Set(result.map(row => row.line_id))
    if ([...props.lines.keys()].some(id => !ids.has(id))) throw new Error('待核明细已变化，请返回编辑页核对版本。')
    items.value = result.map(row => ({ ...row, reason: reasonLabels.get(row.reason) ?? row.reason }))
  } catch (cause) {
    if (!controller.signal.aborted) error.value = materialCatalogError(cause)
  } finally {
    loading.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => controller.abort())

async function advance(row: BomPendingCatalogItem) {
  await nextTick()
  const rows = visibleRows.value
  const index = rows.indexOf(row)
  const next = [...rows.slice(index + 1), ...rows.slice(0, index)].find(item => !selected(item))
  if (next) list.value?.querySelector<HTMLElement>(`[data-line-id="${next.line_id}"]`)?.scrollIntoView?.({ block: 'start' })
}

// 面板只编辑独立副本，选择单位时产生的数量重置不能传回原行。
const manual = ref<BomLineInput>()
const pickerKey = ref(0)
const manualCatalog = shallowRef<MaterialCatalog>()
function edit(row: BomPendingCatalogItem, candidate?: BomCatalogCandidate) {
  const line = props.lines.get(row.line_id)
  if (!line || locked.value) return
  pickerKey.value++
  manualCatalog.value = undefined
  manual.value = {
    ...line, material_catalog_id: candidate?.id, material_catalog_archived: false, part_name: candidate?.name || '',
    material_selection_snapshot: undefined, unit: line.component_kind ? line.unit : '',
    material_selection: candidate ? {
      catalog_version: '', scope: 'BASE', attributes: {},
      processing_state: row.section === '裁剪明细' ? 'PROCESSED' : 'RAW',
      ...(row.section === '裁剪明细' && !line.component_kind ? { semi_kind: 'CUTTING' as const } : {}),
    } : undefined,
  }
}
function apply(row: BomPendingCatalogItem, catalog: MaterialCatalog, selection: MaterialSelectionInput) {
  if (catalog.category_key !== bomCatalogCategories[row.section] || catalog.updated_at !== selection.catalog_version) {
    ElMessage.warning('档案分区或版本已变化，请重新读取后再选。')
    return
  }
  const line = props.lines.get(row.line_id)
  if (!line) return
  // 部位和裁片只引用品名，使用本行的公共单位，不套用档案采购单位。
  if (!line.component_kind) {
    const unit = catalog.units.find(item => item.scope === 'BASE' && item.selectable !== false
      && (selection.unit_id ? item.unit_id === selection.unit_id : item.unit_name === selection.unit_name))
    if (!unit || !Object.keys(selection.attributes).length) {
      ElMessage.warning('请选择具体属性和单位。')
      return
    }
    if (line.unit && unit.unit_name !== line.unit) {
      ElMessage.warning(`原行单位是${line.unit}，所选档案单位是${unit.unit_name}，请返回编辑页核实换算。`)
      return
    }
    if (row.section === '裁剪明细' && !selection.completed_craft) {
      ElMessage.warning('请选择裁片已完成工艺。')
      return
    }
  }
  emit('choose', row.line_id, catalog, selection)
  manual.value = undefined
  void advance(row)
}
function applyManual(row: BomPendingCatalogItem) {
  const draft = manual.value
  const catalog = manualCatalog.value
  if (!draft?.material_selection || !catalog || catalog.id !== draft.material_catalog_id) {
    ElMessage.warning('请先选择档案并补齐属性。')
    return
  }
  const selection = JSON.parse(JSON.stringify(draft.material_selection))
  if (draft.component_kind) selection.catalog_version = catalog.updated_at
  apply(row, catalog, selection)
}
async function choose(row: BomPendingCatalogItem, candidate: BomCatalogCandidate) {
  if (locked.value || candidate.category !== row.section) return
  if (!candidate.selection) return edit(row, candidate)
  applying.value = row.line_id
  try {
    const { data } = await fetchMaterialCatalog(candidate.id)
    if (controller.signal.aborted) return
    if (data.id !== candidate.id) throw new Error('档案与当前候选不一致，请重新读取。')
    apply(row, data, candidate.selection)
  } catch (cause) {
    if (!controller.signal.aborted) ElMessage.error(materialCatalogError(cause))
  } finally {
    applying.value = ''
  }
}
</script>

<template>
  <AppWindowDialog :model-value="true" title="待核选档" :width="1080" height="80vh"
    :minimizable="false" :close-on-click-modal="false" @update:model-value="emit('close')">
    <div class="catalog-review">
      <header>
        <strong>生产任务单号 {{ bom.production_task_number }} · {{ bom.product_name_snapshot }} {{ bom.product_color_snapshot }}</strong>
        <span>BOM {{ bom.bom_number }}</span>
        <span v-if="rows.length" class="progress" role="status">已选 {{ completed }} / {{ rows.length }} 行 · 需保存草稿</span>
      </header>
      <div v-if="error" role="alert">{{ error }} <ElButton link type="primary" @click="load">重新加载</ElButton></div>
      <p v-else-if="loading" role="status">正在读取原表和候选档案…</p>
      <template v-else>
        <div class="filters">
          <ElSelect v-model="section" :disabled="!!manual" clearable aria-label="筛选分区" placeholder="全部分区">
            <ElOption v-for="value in sections" :key="value" :value="value" :label="value" />
          </ElSelect>
          <ElSelect v-model="reason" :disabled="!!manual" clearable aria-label="筛选待核原因" placeholder="全部原因">
            <ElOption v-for="value in reasons" :key="value" :value="value" :label="value" />
          </ElSelect>
          <ElInput v-model="keyword" :disabled="!!manual" clearable placeholder="搜索原表品名、规格或格址" aria-label="搜索原表" />
        </div>
        <div ref="list" class="review-list">
          <ElEmpty v-if="!visibleRows.length" description="没有符合筛选条件的待核行" :image-size="60" />
          <article v-for="row in visibleRows" :key="row.line_id" :data-line-id="row.line_id">
            <header>
              <strong>{{ row.source_name || '原品名待补' }}</strong>
              <span>{{ row.section }}</span>
              <span v-if="row.sheet || row.cell">{{ [row.sheet, row.cell].filter(Boolean).join(' · ') }}</span>
              <span v-if="row.unit">单位 {{ row.unit }}</span>
              <span v-if="selected(row)" class="chosen">已选 {{ lines.get(row.line_id)?.part_name }}</span>
              <span v-else class="reason">{{ row.reason }}</span>
              <ElButton v-if="selected(row)" type="primary" link :disabled="locked || !!manual" @click="emit('undo', row.line_id)">撤销</ElButton>
            </header>
            <p class="original">{{ row.reason === '档案已归档，请重新选档' ? '原单明细' : '原表原文' }}　{{ row.source_text || row.source_name || '原格内容待补' }}<template v-if="row.source_specification && !row.source_text?.includes(row.source_specification)">　{{ row.source_specification }}</template></p>
            <table v-if="row.candidates.length" :aria-label="row.cell + ' 候选档案'">
              <thead><tr><th>候选档案</th><th>分区</th><th>规格</th><th>已确认 BOM 使用</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="candidate in row.candidates.slice(0, 3)" :key="candidate.id" :class="{ active: selected(row) === candidate.id }">
                  <td>{{ candidate.name }}</td>
                  <td>{{ candidate.category }}</td>
                  <td>{{ candidate.specification || '规格待补' }}</td>
                  <td>{{ candidate.confirmed_bom_count }} 次</td>
                  <td>
                    <span v-if="candidate.category !== row.section">跨分区待核</span>
                    <ElButton v-else link type="primary" :disabled="locked || !!manual" @click="choose(row, candidate)">
                      {{ !candidate.selection ? '补齐属性' : selected(row) === candidate.id ? '已选定' : '选定' }}
                    </ElButton>
                  </td>
                </tr>
              </tbody>
            </table>
            <span v-else>未找到候选，可在当前分区搜索。</span>
            <div v-if="manual && manual.id === row.line_id" class="picker">
              <MaterialSelectionPanel :key="pickerKey" :line="manual" :section-title="row.section" catalog-only
                :component-reference="!!manual.component_kind"
                :fixed-unit="row.section === '管材类' ? '根' : row.section === '面料类' ? '米' : undefined"
                @loaded="manualCatalog = $event" />
              <ElButton @click="manual = undefined">取消</ElButton>
              <ElButton type="primary" :disabled="locked" @click="applyManual(row)">应用选择</ElButton>
            </div>
            <div v-else class="actions">
              <ElButton link type="primary" :disabled="locked || !!manual" @click="edit(row)">搜索其他档案</ElButton>
              <ElButton v-if="!selected(row)" link :disabled="locked || !!manual" @click="advance(row)">暂时跳过</ElButton>
            </div>
          </article>
        </div>
      </template>
    </div>
    <template #footer>
      <span v-if="manual" class="picker-hint">请先应用或取消当前属性选择</span>
      <ElButton @click="emit('close')">返回编辑</ElButton>
      <ElButton type="primary" :loading="busy" :disabled="locked || loading || !!error || !!manual" @click="emit('save')">保存草稿</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.catalog-review { display: flex; height: 100%; flex-direction: column; gap: 12px; font-size: 13px; color: var(--erp-color-text-secondary); }
header, .filters, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
strong { font-size: 15px; color: var(--erp-color-text-primary); }
.progress { margin-left: auto; font-variant-numeric: tabular-nums; }
.chosen, .progress { color: var(--erp-color-brand); }
.reason { color: var(--el-color-warning-dark-2); }
.filters { display: grid; grid-template-columns: 150px minmax(200px, 1fr) minmax(190px, 1fr); }
.review-list { min-height: 0; overflow: auto; border-top: 1px solid var(--erp-table-border); }
article { padding: 12px 4px; border-bottom: 1px solid var(--erp-table-border); overflow-wrap: anywhere; }
.original { margin: 6px 0 10px; color: var(--erp-color-text-primary); white-space: pre-wrap; }
table { width: 100%; min-width: 590px; table-layout: fixed; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { padding: 5px 10px; text-align: left; border-bottom: 1px solid var(--erp-table-border); }
th { background: var(--erp-table-header-background); font-weight: 500; }
th:nth-child(2) { width: 13%; }
th:nth-child(3) { width: 34%; }
th:nth-child(4) { width: 15%; }
th:last-child { width: 12%; }
td { color: var(--erp-color-text-primary); }
.active { background: var(--erp-color-selected); }
.actions, .picker { margin-top: 8px; }
.picker :deep(.maintain-link) { display: none; }
.picker .material-selection-field { margin-bottom: 10px; }
.picker-hint { margin-right: auto; font-size: 13px; color: var(--erp-color-text-secondary); }
@media (max-width: 700px) { .filters { grid-template-columns: 1fr 1fr; } .filters .el-input { grid-column: 1 / -1; } }
</style>
