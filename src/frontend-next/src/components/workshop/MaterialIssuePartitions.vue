<script setup lang="ts">
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import type { SelectInstance } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue'
import type { MaterialRequirement, MaterialIssueBatch, MaterialIssueLineType, SewingSetInputs } from '@/types/materialIssue'
import SewingColorQuantities from './SewingColorQuantities.vue'
import FabricPlanColors from '@/components/outsourcing/FabricPlanColors.vue'
import { sewingPieceChoices, type SewingPieceChoice } from '@/utils/sewingPieceChoices'
import { decimalUnits } from '@/utils/outsourcingQuantities'
import { assemblySection, isRawIssuePipe, issueLineQuantityText, issuePipeLengthText, issuePipePlan, issueQuantityError, issueQuantityText, issueQuantityUnit, issueSelectedQuantityError, issueSetQuantity, issueSetUsage, sewingSetQuantity, uniqueIssueColor } from '@/utils/materialIssueQuantities'
import { attributeFields, issueColor, materialValue, specificationValue as issueSpecification, tooltipKeys } from '@/views/workshop/material-issues/materialIssueDisplay'

const props = withDefaults(defineProps<{
  requirements: MaterialRequirement[]
  selected: Record<string, string>
  /** 智能体替他填的数量，还没改过的加底色 */
  assistantQuantities?: Record<string, string>
  allocations: Record<string, MaterialIssueBatch[]>
  taskMetal?: boolean
  taskSewing?: boolean
  taskAssembly?: boolean
  taskMaterials?: boolean
  taskPackaging?: boolean
  showSemiPartition?: boolean
  showPipeDeductionColumns?: boolean
  pipeInRoots?: boolean
  useReferenceSets?: boolean
  referenceSets?: number | null
  semiSetCount?: (row: MaterialRequirement) => number | null
  referenceColorId?: string
  sewingCounts?: SewingSetInputs
  productUnits?: Map<string, string>
  orderCounts?: Map<string, string>
}>(), {
  showSemiPartition: true,
  showPipeDeductionColumns: true,
  pipeInRoots: false,
  referenceSets: null,
  productUnits: () => new Map<string, string>(),
  orderCounts: () => new Map<string, string>(),
  sewingCounts: () => ({ RAW: {}, SEMI: {} }),
})
const emit = defineEmits<{ confirmColors: [type: MaterialIssueLineType, counts: Record<string, string>] }>()
const picker = ref<'RAW' | 'SEMI'>('RAW')
const visible = ref(false)
const search = ref('')
const draftSelectedIds = ref<Set<string>>(new Set())
const processingStatus = ref('')
const colorId = ref('')
const filters = ref<Record<MaterialIssueLineType, string[]>>({ RAW: [], SEMI: [] })
const draftColors = computed(() => filters.value[picker.value])
const sewingColorSelect = ref<SelectInstance>()
const assemblyColorSelect = ref<SelectInstance[]>([])
const colorSelect = computed(() => props.taskAssembly ? assemblyColorSelect.value[0] : sewingColorSelect.value)
// 多选后表格高度会变化，跟随自动居中的弹窗更新下拉位置。
let colorObserver: ResizeObserver | undefined
function followColorMenu(opened: boolean) {
  colorObserver?.disconnect()
  if (!opened || typeof ResizeObserver === 'undefined') return
  const dialog = colorSelect.value?.$el.closest('.app-window-dialog')
  if (!dialog) return
  colorObserver = new ResizeObserver(() => colorSelect.value?.updateTooltip())
  colorObserver.observe(dialog)
}
onBeforeUnmount(() => colorObserver?.disconnect())
const rawLabel = computed(() => props.taskSewing ? '辅料' : '原材料')
const semiLabel = computed(() => props.taskSewing ? '裁片' : '半成品')
const pickerTitle = computed(() => {
  if (props.taskPackaging) return '选择整单包材'
  if (picker.value === 'RAW') return '添加' + rawLabel.value
  if (props.taskAssembly) return '添加半成品'
  return props.taskSewing ? '添加裁片' : '添加裁片或部位半成品'
})
const raw = computed(() => chosen('RAW'))
const semi = computed(() => chosen('SEMI'))
const hasPublicSemi = computed(() => props.requirements.some(row => row.line_type === 'SEMI' && row.stock_mode === 'PUBLIC_V2'))
const statusOptions = ['已喷塑', '未喷塑']
const processingStatusLabel = (row: MaterialRequirement) => {
  if (row.processing_status) return row.processing_status
  const code = row.conversion_snapshot?.public_identity?.identity_snapshot?.completed_craft?.code
  if (code === 'POWDER_COATING' || row.completed_craft?.includes('喷塑')) return '已喷塑'
  if (code === 'METAL' || row.completed_craft?.includes('金工')) return '未喷塑'
  return row.completed_craft || '—'
}
const rawRows = computed(() => props.requirements.filter(r => r.line_type === 'RAW' && (!props.pipeInRoots || isRawIssuePipe(r))))
const semiRows = computed(() => props.requirements.filter(r => r.line_type === 'SEMI'))
const availableSemi = computed(() => semiRows.value.filter(r =>
  (decimalUnits(String(r.available_stock ?? '0')) || 0n) > 0n || (decimalUnits(String(r.direct_available_quantity ?? '0')) || 0n) > 0n))
function assemblySections(rows: MaterialRequirement[]) {
  const groups: Record<string, MaterialRequirement[]> = {}
  for (const row of rows) (groups[assemblySection(row)] ??= []).push(row)
  const labels = { PIPE: '管材', SEWN_PART: '车缝部位', OTHER: '其他半成品' }
  return Object.entries(labels).filter(([key]) => groups[key]).map(([key, label]) => ({ key, label, rows: groups[key]! }))
}

// 两表的属性列合计同宽，后面的数量和操作列上下对齐。
const selectedSections = computed(() => props.taskAssembly ? assemblySections(semi.value)
  : [{ key: 'SEMI', label: '', rows: semi.value }])
const sewingColors = computed(() => props.taskSewing && props.requirements.some(r => r.product_color_options?.length))
const colors = computed(() => {
  const options = new Map<string, string>()
  for (const row of props.requirements) {
    if (props.taskAssembly && (row.line_type !== 'SEMI' || assemblySection(row) !== 'SEWN_PART')) continue
    if (sewingColors.value) {
      for (const option of row.product_color_options ?? []) options.set(option.id, option.label)
    } else if (row.product_color_option) {
      options.set(row.product_color_option.id, row.product_color_option.label)
    }
  }
  return options
})
const emptyRawText = computed(() => {
  if (props.taskPackaging) return '当前任务和车间暂无可领包材'
  if (props.taskMetal) return '请选择本任务的管材'
  if (props.taskSewing && !rawRows.value.length) return '本任务暂无可选的车缝辅料'
  return props.taskMaterials ? '请选择本任务的' + rawLabel.value : '请选择本产品、本车间的原材料'
})
const emptyPickerText = computed(() => {
  if (sewingColors.value && !draftColors.value.length) return '请先选择产品颜色'
  if (sewingColors.value && !search.value) {
    const label = draftColors.value.length === 1 ? colors.value.get(draftColors.value[0]!) : '所选颜色'
    return label + '暂无可领的' + (picker.value === 'RAW' ? rawLabel.value : semiLabel.value)
  }
  if (picker.value === 'RAW' && props.taskSewing && !rawRows.value.length) return emptyRawText.value
  if (!props.taskAssembly && picker.value === 'SEMI' && colors.value.has(colorId.value) && !search.value && !processingStatus.value) {
    return `${colors.value.get(colorId.value)}暂无可领的${semiLabel.value}`
  }
  return '当前范围没有可领库存或材料'
})
const emptyPartText = computed(() => {
  if (search.value || !colors.value.size) return emptyPickerText.value
  if (!draftColors.value.length) return '请先选择产品颜色'
  const label = draftColors.value.length === 1 ? colors.value.get(draftColors.value[0]!) : '所选颜色'
  return label + '暂无可领的车缝部位'
})
// 切换类别保留弹窗内的整份勾选。移除某个颜色时，只移除该色独用的行。
const selectionRows = computed(() => props.taskSewing || props.taskAssembly ? props.requirements
  : picker.value === 'RAW' ? rawRows.value : semiRows.value)
const pickerSummary = computed(() => {
  const count = draftSelectedIds.value.size
  if (!props.taskSewing) return `已选 ${count} 项`
  const rawCount = rawRows.value.filter(row => draftSelectedIds.value.has(row.requirement_id)).length
  return `辅料 ${rawCount} 项 · 裁片 ${count - rawCount} 项`
})
function matchesColor(row: MaterialRequirement) {
  if (props.taskAssembly) {
    return assemblySection(row) !== 'SEWN_PART' || !row.product_color_option || draftColors.value.includes(row.product_color_option.id)
  }
  // 接口已按库存实物合并辅料。筛选整行，避免按颜色展开后重复领取共用辅料。
  return sewingColors.value ? row.product_color_options?.some(option => draftColors.value.includes(option.id))
    : !row.product_color_option || row.product_color_option.id === colorId.value
}
function changeColors(ids: string[]) {
  filters.value[picker.value] = ids
  search.value = ''
  for (const row of selectionRows.value) {
    if (row.line_type === picker.value && !matchesColor(row)) draftSelectedIds.value.delete(row.requirement_id)
  }
}
function matchesSearch(row: MaterialRequirement) {
  return [row.material_name, ...(row.part_names || []), row.conversion_snapshot?.part_name,
    row.material, row.specification, row.color].join(' ').includes(search.value)
}
const matchesStatus = (row: MaterialRequirement) => !processingStatus.value || processingStatusLabel(row) === processingStatus.value
const candidates = computed(() => (picker.value === 'RAW' ? rawRows.value : availableSemi.value).filter(row =>
  matchesColor(row) && matchesStatus(row) && matchesSearch(row)))
const candidateSections = computed(() => {
  if (sewingColors.value && picker.value === 'SEMI' && draftColors.value.length > 1) {
    return [{ key: 'SEMI', label: '', rows: sewingPieceChoices(candidates.value) }]
  }
  if (!props.taskAssembly || picker.value !== 'SEMI') return [{ key: picker.value, label: '', rows: candidates.value }]
  return assemblySections(availableSemi.value).map(section => ({
    ...section,
    rows: section.rows.filter(row => matchesSearch(row)
      && (section.key !== 'SEWN_PART' || matchesColor(row))
      && (section.key !== 'PIPE' || matchesStatus(row))),
  }))
})
const allVisibleSelected = computed(() => candidates.value.length > 0 && candidates.value.every(row => draftSelectedIds.value.has(row.requirement_id)))
const pipeRows = computed(() => raw.value.filter(isRawIssuePipe))
const showPipeDeduction = computed(() => !props.pipeInRoots && props.showPipeDeductionColumns && pipeRows.value.length > 0)
const rootPipe = (row: MaterialRequirement) => props.pipeInRoots && isRawIssuePipe(row)
const rawQuantity = (row: MaterialRequirement, value: string) => issueLineQuantityText(value, row, props.pipeInRoots)

const name = (r: MaterialRequirement) => r.conversion_snapshot?.part_name || r.material_name
const partNames = (r: MaterialRequirement) => !props.taskMaterials && r.material_catalog_id && r.conversion_snapshot?.public_bom_snapshot?.line?.part_name
  ? r.conversion_snapshot.public_bom_snapshot.line.part_name : r.part_names?.length ? r.part_names.join('、') : (r.conversion_snapshot?.part_name || '—')
const specificationValue = (row: MaterialRequirement) => issueSpecification(row, props.taskMaterials)
const colorValue = (row: MaterialRequirement, preferActual = false) => issueColor(row, preferActual || props.taskMaterials)
function chosen(type: string) { return props.requirements.filter(r => r.line_type === type && r.requirement_id in props.selected) }
function switchPicker(type: 'RAW' | 'SEMI') {
  if (sewingColors.value && !filters.value[type].length) filters.value[type] = [...draftColors.value]
  picker.value = type
  search.value = ''
  processingStatus.value = ''
  if (visible.value && props.taskAssembly && type === 'SEMI') void nextTick(openColorMenu)
}
function open(type: 'RAW' | 'SEMI') {
  switchPicker(type)
  draftSelectedIds.value = new Set(selectionRows.value
    .filter(row => row.requirement_id in props.selected)
    .map(row => row.requirement_id))
  if (props.taskAssembly) {
    const chosenColors = new Set(semi.value.filter(row => assemblySection(row) === 'SEWN_PART').map(row => row.product_color_option?.id))
    filters.value.SEMI = [...colors.value.keys()].filter(id => colors.value.size === 1 || chosenColors.has(id))
  } else if (sewingColors.value) {
    for (const kind of ['RAW', 'SEMI'] as const) {
      filters.value[kind] = colors.value.size === 1 ? [...colors.value.keys()]
        : Object.keys(props.sewingCounts[kind]).filter(id => colors.value.has(id))
    }
  } else {
    const colored = availableSemi.value.filter(row => row.product_color_option)
    const chosenColor = colored.find(r => draftSelectedIds.value.has(r.requirement_id))
      ?? colored.find(r => Number(r.max_issue_quantity) > 0 || Number(r.direct_available_quantity) > 0)
    colorId.value = chosenColor?.product_color_option?.id ?? colors.value.keys().next().value ?? ''
  }
  visible.value = true
}
function openColorMenu() {
  const select = colorSelect.value
  if (!visible.value || !select || colors.value.size < 2 || draftColors.value.length) return
  select.focus()
  if (!select.expanded) select.toggleMenu()
}
function openInitialRawPicker() {
  if (rawRows.value.length) open('RAW')
  else if ((props.taskSewing || props.taskAssembly) && availableSemi.value.length) open('SEMI')
}
// 选料窗口的状态给新前端的操作引导用
defineExpose({ openInitialRawPicker, visible, picker, draftSelectedIds, draftColors, sewingColors })
function setDraftSelected(row: MaterialRequirement, checked: boolean) {
  const next = new Set(draftSelectedIds.value)
  if (checked) next.add(row.requirement_id)
  else next.delete(row.requirement_id)
  draftSelectedIds.value = next
}
function isPicked(row: SewingPieceChoice) {
  return (row.members || [row]).every(item => draftSelectedIds.value.has(item.requirement_id))
}
function addCandidate(row: SewingPieceChoice) {
  const checked = !isPicked(row)
  for (const item of row.members || [row]) setDraftSelected(item, checked)
}
function selectedCounts(type: MaterialIssueLineType) {
  const ids = new Set(selectionRows.value.filter(row => row.line_type === type && draftSelectedIds.value.has(row.requirement_id))
    .flatMap(row => row.product_color_options?.map(option => option.id) || []))
  return Object.fromEntries(filters.value[type].filter(id => ids.has(id)).map(id => [id, props.sewingCounts[type][id] || '']))
}
function completeSelection() {
  const productId = props.taskAssembly ? uniqueIssueColor(rawRows.value.filter(row => draftSelectedIds.value.has(row.requirement_id))) : ''
  const counts = sewingColors.value ? { RAW: selectedCounts('RAW'), SEMI: selectedCounts('SEMI') } : null
  if (counts) {
    emit('confirmColors', 'RAW', counts.RAW)
    emit('confirmColors', 'SEMI', counts.SEMI)
  }
  for (const row of selectionRows.value) {
    const id = row.requirement_id
    if (!draftSelectedIds.value.has(id)) {
      if (id in props.selected) remove(row, false)
      continue
    }
    if (props.useReferenceSets) {
      if (id in props.selected) continue
      if (props.taskAssembly && row.section_code === 'PACKAGING') {
        props.selected[id] = ''
        continue
      }
      const suggested = counts ? sewingSetQuantity(row, counts[row.line_type])
        : props.taskAssembly && row.line_type === 'SEMI'
        ? issueSetQuantity(row, props.semiSetCount?.(row) ?? null, row.product_color_option?.id)
        : issueSetQuantity(row, props.referenceSets, productId)
      props.selected[id] = suggested ?? ''
    } else if (!props.selected[id]) props.selected[id] = '0'
  }
  // 辅料先确认，接着在原弹窗选同色裁片。关闭第二步时保留已确认的辅料。
  if (props.taskSewing && picker.value === 'RAW' && availableSemi.value.some(matchesColor)) {
    switchPicker('SEMI')
  } else visible.value = false
}
function remove(row: MaterialRequirement, fromTable = true) {
  delete props.selected[row.requirement_id]
  delete props.allocations[row.requirement_id]
  if (!fromTable || !sewingColors.value) return
  const type = row.line_type
  const remaining = new Set(chosen(type).flatMap(item => item.product_color_options?.map(option => option.id) || []))
  emit('confirmColors', type, Object.fromEntries(Object.entries(props.sewingCounts[type]).filter(([id]) => remaining.has(id))))
}
function plan(row: MaterialRequirement) { return issuePipePlan(props.selected[row.requirement_id] || '', row) }
const quantityErrors = computed(() => {
  const errors: Record<string, string> = {}
  const rows = [...raw.value, ...semi.value]
  for (const row of rows) {
    const value = props.selected[row.requirement_id]?.trim()
    if (!value || decimalUnits(value) === 0n) continue
    errors[row.requirement_id] = props.useReferenceSets
      ? issueSelectedQuantityError(value, row, rows, props.selected, false, true)
      : issueQuantityError(value, row, props.pipeInRoots)
  }
  return errors
})
const quantityRuleError = (row: MaterialRequirement) => quantityErrors.value[row.requirement_id] || ''
function quantityPlaceholder(row: MaterialRequirement) {
  if (!props.useReferenceSets) return ''
  if (props.taskAssembly && row.section_code === 'PACKAGING') return '手填实领数量'
  if (props.taskAssembly && row.line_type === 'SEMI') {
    return props.semiSetCount?.(row) && issueSetUsage(row, row.product_color_option?.id) == null ? '缺单套用量，手填' : ''
  }
  if (!props.referenceSets || issueSetUsage(row, props.referenceColorId) != null) return ''
  if (props.taskAssembly) {
    if (!row.product_color_options?.some(option => option.quantity_per_set)) return '缺单套用量，手填'
    return row.product_color_options.length === 1 ? '单色专用，手填' : '分色用量，手填'
  }
  return props.taskMaterials ? '手填实领数量' : '缺单套用量，手填'
}
function focusBelow(event: KeyboardEvent) {
  focusTableInputBelow(event, '.reference-set-field input[inputmode=numeric], .quantity-input input')
}
function zoneNames(row: MaterialRequirement) {
  return [...new Set(row.warehouse_zones || [])]
}
function remainder(row: MaterialRequirement) {
  if (row.source_kind === 'CUTTING_DIRECT') return '车间直交，不扣库存'
  const value = (decimalUnits(row.available_stock) || 0n) - (decimalUnits(props.selected[row.requirement_id]) || 0n)
  return value < 0n ? '库存不足' : `${value / 10000n}.${String(value % 10000n).padStart(4, '0')}`.replace(/\.?0+$/, '') || '0'
}
</script>

<template>
  <div class="issue-partitions" @keydown.down.enter="focusBelow">
    <section class="mi-surface partition" data-testid="raw-partition">
      <header>
        <div><h2>{{ taskPackaging ? '整单包材明细' : rawLabel + '领料' }}</h2><span v-if="pipeInRoots && pipeRows.length">管材按整根领取</span><span v-else-if="showPipeDeduction">管材按支申请，按整根扣库</span></div>
        <div class="raw-actions">
          <ElButton @click="open('RAW')">{{ taskPackaging ? '＋ 选择包材' : '＋ 添加' + rawLabel }}</ElButton>
          <SewingColorQuantities v-if="sewingColors && raw.length" group="辅料" :colors="colors" :units="productUnits" :order-counts="orderCounts"
            :model-value="sewingCounts.RAW" @update:model-value="emit('confirmColors', 'RAW', $event)" />
          <slot v-else-if="!sewingColors" name="order-quantity" :color="referenceColorId && colors.get(referenceColorId)" />
        </div>
      </header>
      <ElTable class="erp-table-editor scroll-actions-table" :data="raw" border :empty-text="emptyRawText" row-key="requirement_id">
         <ElTableColumn label="品名" min-width="150" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
         <ElTableColumn label="部位" min-width="130" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
         <ElTableColumn label="材质" min-width="120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
         <ElTableColumn label="规格" min-width="170" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
        <template v-if="pipeInRoots && pipeRows.length">
          <ElTableColumn label="原管长度" width="112" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template></ElTableColumn>
          <ElTableColumn label="切割长度" width="128" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template></ElTableColumn>
        </template>
         <ElTableColumn label="颜色" :width="taskMaterials ? 220 : 100" :show-overflow-tooltip="taskMaterials"><template #default="{ row }">{{ colorValue(row) }}</template></ElTableColumn>
        <ElTableColumn label="单位" width="70" align="center"><template #default="{ row }">{{ issueQuantityUnit(row, pipeInRoots) }}</template></ElTableColumn>
        <ElTableColumn label="本订单需求" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.required_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单已领取" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.internal_issued_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单已外发" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.outsourcing_issued_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单待审核" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.pending_issue_quantity || '0') }}</template></ElTableColumn>
        <ElTableColumn label="本次可领" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.max_issue_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="库区" min-width="105" show-overflow-tooltip><template #default="{ row }">{{ zoneNames(row).join('、') || '—' }}</template></ElTableColumn>
        <ElTableColumn label="申请数量" width="160" align="center" :fixed="showPipeDeduction ? false : 'right'"><template #default="{ row }"><ElTooltip :visible="useReferenceSets ? undefined : Boolean(quantityRuleError(row))" :disabled="!quantityRuleError(row)" placement="bottom" effect="light" popper-class="material-issue-rule-tooltip" :show-after="0" :hide-after="0" :teleported="true"><template #content><span role="alert">{{ quantityRuleError(row) }}</span></template><ElInput v-model="selected[row.requirement_id]" class="quantity-input" :placeholder="quantityPlaceholder(row)" :class="{ 'is-rule-error': Boolean(quantityRuleError(row)), 'is-assistant-filled': assistantQuantities?.[row.requirement_id] === selected[row.requirement_id] }" :aria-invalid="Boolean(quantityRuleError(row))" :aria-label="`${name(row)}申请数量`" :inputmode="rootPipe(row) ? 'numeric' : undefined"><template v-if="rootPipe(row)" #suffix>根</template></ElInput></ElTooltip></template></ElTableColumn>
        <ElTableColumn v-if="showPipeDeduction" label="每根切割" width="110"><template #default="{ row }">{{ isRawIssuePipe(row) ? `${row.conversion_snapshot?.pieces_per_bar} 支` : '—' }}</template></ElTableColumn>
        <ElTableColumn v-if="showPipeDeduction" label="预计扣根数" width="115"><template #default="{ row }">{{ isRawIssuePipe(row) ? `${plan(row).bars} 根` : '—' }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="72" fixed="right"><template #default="{ row }"><ElButton link type="danger" @click="remove(row)">移除</ElButton></template></ElTableColumn>
      </ElTable>
      <div v-if="showPipeDeduction" class="partition-note"><b>换算规则</b>　申请支数 ÷ 每根切割支数 = 整根数。系统按相同物料和规格的合格库存自动分配。</div>
    </section>
    <section v-if="showSemiPartition" class="mi-surface partition" data-testid="semi-partition">
      <header>
        <div><h2>{{ taskSewing ? '裁片领料' : taskAssembly ? '半成品领料' : '裁片与部位半成品领料' }}</h2><span v-if="!taskAssembly && !taskSewing">管材按支，裁片和部位按各行单位领取</span></div>
        <div class="raw-actions">
          <ElButton @click="open('SEMI')">＋ 添加{{ semiLabel }}</ElButton>
          <SewingColorQuantities v-if="sewingColors && semi.length" group="裁片" :colors="colors" :units="productUnits" :order-counts="orderCounts"
            :model-value="sewingCounts.SEMI" @update:model-value="emit('confirmColors', 'SEMI', $event)" />
        </div>
      </header>
      <div v-if="!selectedSections.length" class="partition-empty">本次尚未选择半成品</div>
      <section v-for="section in selectedSections" :key="section.key" :data-section="section.key" :aria-label="section.label || undefined">
        <div v-if="section.label" class="selected-heading">
          <h3>{{ section.label }}</h3>
          <slot name="section-quantity" :section="section.key" />
        </div>
        <ElTable class="erp-table-editor scroll-actions-table" :data="section.rows" border :empty-text="taskSewing ? '本次尚未选择裁片' : '本次尚未选择裁片或部位半成品'" row-key="requirement_id">
          <ElTableColumn v-if="requirements.some(row => row.direct_available_quantity !== undefined)" label="来源" width="165"><template #default="{ row }"><ElSelect v-if="row.direct_available_quantity !== undefined" :model-value="row.source_kind || 'STOCK'" :aria-label="`${row.material_name}领料来源`" @update:model-value="row.source_kind = $event"><ElOption label="库存领料" value="STOCK" /><ElOption label="裁剪车间直交" value="CUTTING_DIRECT" /></ElSelect><span v-else>库存领料</span></template></ElTableColumn>
          <ElTableColumn :label="section.key === 'PIPE' ? '管件名称' : section.key === 'SEWN_PART' ? '部位' : taskSewing ? '裁片名称' : '半成品 / 部位'" :min-width="taskAssembly ? 106 : 180" :show-overflow-tooltip="taskAssembly"><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
          <ElTableColumn label="材质" :min-width="section.key === 'PIPE' ? 110 : section.key === 'SEWN_PART' ? 164 : 120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
          <ElTableColumn :label="section.key === 'PIPE' ? '规格 / 壁厚 / 下料长' : '规格'" :min-width="section.key === 'PIPE' ? 210 : section.key === 'SEWN_PART' ? 84 : 170" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
          <ElTableColumn :label="section.key === 'PIPE' ? '喷塑颜色' : '颜色'" :width="section.key === 'PIPE' ? 140 : taskAssembly ? 212 : 100" show-overflow-tooltip><template #default="{ row }">{{ colorValue(row, true) }}</template></ElTableColumn>
          <ElTableColumn label="加工状态" :width="taskAssembly ? 90 : 110"><template #default="{ row }">{{ processingStatusLabel(row) }}</template></ElTableColumn>
          <ElTableColumn label="库区" min-width="140" show-overflow-tooltip><template #default="{ row }">{{ row.source_kind === 'CUTTING_DIRECT' ? '裁剪车间直交' : row.warehouse_zone || '—' }}</template></ElTableColumn>
          <template v-if="hasPublicSemi">
            <ElTableColumn label="本订单需求" width="110"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.required_quantity) : '—' }}</template></ElTableColumn>
            <ElTableColumn label="本订单已领取" width="120"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.internal_issued_quantity) : '—' }}</template></ElTableColumn>
            <ElTableColumn label="本订单待审核" width="120"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.pending_issue_quantity || '0') : '—' }}</template></ElTableColumn>
          </template>
          <ElTableColumn v-if="!hasPublicSemi" label="合格库存" width="130"><template #default="{ row }">{{ issueQuantityText(row.available_stock) }} {{ row.unit }}</template></ElTableColumn>
          <ElTableColumn v-if="hasPublicSemi" label="本次可领" :width="taskAssembly ? 100 : 110"><template #default="{ row }">{{ issueQuantityText(row.source_kind === 'CUTTING_DIRECT' ? row.direct_available_quantity : row.max_issue_quantity) }} {{ row.unit }}</template></ElTableColumn>
          <ElTableColumn :label="hasPublicSemi ? '预计库存结余' : '预计结余'" :width="taskAssembly ? 115 : 130"><template #default="{ row }">{{ remainder(row) }} {{ row.source_kind === 'CUTTING_DIRECT' ? '' : row.unit }}</template></ElTableColumn>
          <ElTableColumn label="申请数量" width="160" align="center" :fixed="showPipeDeduction ? false : 'right'"><template #default="{ row }"><ElTooltip :visible="useReferenceSets ? undefined : Boolean(quantityRuleError(row))" :disabled="!quantityRuleError(row)" placement="bottom" effect="light" popper-class="material-issue-rule-tooltip" :show-after="0" :hide-after="0" :teleported="true"><template #content><span role="alert">{{ quantityRuleError(row) }}</span></template><ElInput v-model="selected[row.requirement_id]" class="quantity-input" :placeholder="quantityPlaceholder(row)" :class="{ 'is-rule-error': Boolean(quantityRuleError(row)) }" :aria-invalid="Boolean(quantityRuleError(row))" :aria-label="`${row.material_name}${semiLabel}申请数量`" inputmode="numeric"><template #suffix>{{ row.unit }}</template></ElInput></ElTooltip></template></ElTableColumn>
          <ElTableColumn label="操作" width="72" fixed="right"><template #default="{ row }"><ElButton link type="danger" @click="remove(row)">移除</ElButton></template></ElTableColumn>
        </ElTable>
      </section>
    </section>
    <AppWindowDialog v-model="visible" :title="pickerTitle" :width="1680" @opened="openColorMenu">
      <div class="selector-content">
        <div class="selector-filters">
          <ElRadioGroup v-if="taskSewing || taskAssembly" :model-value="picker" aria-label="领料类别" @update:model-value="switchPicker($event === 'RAW' ? 'RAW' : 'SEMI')">
            <ElRadioButton value="RAW">{{ rawLabel }}</ElRadioButton>
            <ElRadioButton value="SEMI">{{ semiLabel }}</ElRadioButton>
          </ElRadioGroup>
          <div v-if="sewingColors" class="color-filter">
            <span>产品颜色</span>
            <ElSelect ref="sewingColorSelect" :model-value="draftColors" multiple collapse-tags collapse-tags-tooltip
              filterable default-first-option :reserve-keyword="false" aria-label="领料产品颜色"
              placeholder="请选择产品颜色" :disabled="colors.size === 1" @update:model-value="changeColors" @visible-change="followColorMenu">
              <ElOption v-for="[id, label] in colors" :key="id" :value="id" :label="label" />
            </ElSelect>
          </div>
          <div v-else-if="!taskAssembly && picker === 'SEMI' && colors.size > 1" class="color-filter">
            <span>产品颜色</span>
            <ElRadioGroup v-model="colorId" :aria-label="semiLabel + '产品颜色'">
              <ElRadioButton v-for="[id, label] in colors" :key="id" :value="id" :title="label">{{ label }}</ElRadioButton>
            </ElRadioGroup>
          </div>
          <ElInput v-model="search" clearable placeholder="搜索物料、部位、规格或颜色" aria-label="搜索可领材料" />
          <ElSelect v-if="picker === 'SEMI' && !taskSewing && !taskAssembly" v-model="processingStatus" placeholder="加工状态：全部" aria-label="加工状态筛选" clearable>
            <ElOption label="加工状态：全部" value="" />
            <ElOption v-for="status in statusOptions" :key="status" :label="status" :value="status" />
          </ElSelect>
          <ElButton v-if="picker === 'SEMI'" type="primary">查询</ElButton>
        </div>
        <div v-if="!candidateSections.length" class="partition-empty">{{ emptyPickerText }}</div>
        <section v-for="section in candidateSections" :key="section.key" :data-section="section.key" :aria-label="section.label || undefined">
          <div v-if="section.label" class="section-heading">
            <h3>{{ section.label }}</h3>
            <ElSelect v-if="section.key === 'PIPE'" v-model="processingStatus" placeholder="加工状态：全部" aria-label="加工状态筛选" clearable>
              <ElOption label="加工状态：全部" value="" />
              <ElOption v-for="status in statusOptions" :key="status" :label="status" :value="status" />
            </ElSelect>
            <div v-if="section.key === 'SEWN_PART' && colors.size > 1" class="color-filter">
              <span>产品颜色</span>
              <ElSelect ref="assemblyColorSelect" :model-value="draftColors" multiple collapse-tags collapse-tags-tooltip
                filterable default-first-option :reserve-keyword="false" aria-label="车缝部位产品颜色"
                placeholder="请选择产品颜色" @update:model-value="changeColors" @visible-change="followColorMenu">
                <ElOption v-for="[id, label] in colors" :key="id" :value="id" :label="label" />
              </ElSelect>
            </div>
          </div>
          <ElTable :data="section.rows" class="candidate-table" border :max-height="section.label && candidateSections.length > 1 ? 300 : 540" row-key="requirement_id" :empty-text="section.key === 'SEWN_PART' ? emptyPartText : emptyPickerText" :row-class-name="({ row }: { row: MaterialRequirement }) => isPicked(row) ? 'is-picked' : ''" @row-click="addCandidate">
            <template v-if="picker === 'SEMI'">
              <ElTableColumn :label="section.key === 'PIPE' ? '管件名称' : taskSewing ? '裁片名称' : '部位'" :width="taskAssembly ? undefined : 120" min-width="120" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ taskAssembly ? row.material_name : partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
              <ElTableColumn label="材质" :width="taskAssembly ? undefined : 156" min-width="156" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
              <ElTableColumn :label="section.key === 'PIPE' ? '规格 / 壁厚 / 下料长' : '规格'" :width="taskAssembly ? undefined : 120" :min-width="taskAssembly ? 220 : 120" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
              <ElTableColumn :label="section.key === 'PIPE' ? '喷塑颜色' : '颜色'" min-width="240" show-overflow-tooltip>
                <template #default="{ row }">
                  <FabricPlanColors v-if="row.colors" :colors="row.colors" :label="row.material_name + '公共可用'" :unit="row.unit" />
                  <template v-else>{{ colorValue(row, true) }}</template>
                </template>
              </ElTableColumn>
              <ElTableColumn label="加工状态" width="110"><template #default="{ row }">{{ processingStatusLabel(row) }}</template></ElTableColumn>
              <ElTableColumn label="公共可用" width="120" align="center"><template #default="{ row }">{{ issueQuantityText(row.available_stock) }} {{ row.unit }}</template></ElTableColumn>
              <ElTableColumn v-if="requirements.some(row => row.direct_available_quantity !== undefined)" label="车间可直交" width="120"><template #default="{ row }">{{ row.direct_available_quantity === undefined ? '—' : `${issueQuantityText(row.direct_available_quantity)} ${row.unit}` }}</template></ElTableColumn>
              <ElTableColumn label="操作" width="90" align="center"><template #default="{ row }"><ElButton size="small" :type="isPicked(row) ? 'success' : 'primary'" @click.stop="addCandidate(row)">{{ isPicked(row) ? '已添加' : '添加' }}</ElButton></template></ElTableColumn>
            </template>
            <template v-else>
              <ElTableColumn width="52" align="center" header-align="center"><template #header><ElCheckbox :model-value="allVisibleSelected" aria-label="选择材料" @change="(value: boolean | string | number) => candidates.forEach(row => setDraftSelected(row, Boolean(value)))" @click.stop /></template><template #default="{ row }"><ElCheckbox :model-value="draftSelectedIds.has(row.requirement_id)" :aria-label="`选择${name(row)}`" @change="(value: boolean | string | number) => setDraftSelected(row, Boolean(value))" @click.stop /></template></ElTableColumn>
              <ElTableColumn label="品名" min-width="145" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys"><span :data-material-name="row.material_name">{{ row.material_name }}</span></BomAttributesTooltip></template></ElTableColumn>
              <ElTableColumn label="部位" min-width="125" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
              <ElTableColumn label="材质" min-width="120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
              <ElTableColumn label="规格" min-width="165" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
              <template v-if="pipeInRoots">
                <ElTableColumn label="原管长度" width="112" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template></ElTableColumn>
                <ElTableColumn label="切割长度" width="128" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template></ElTableColumn>
              </template>
              <ElTableColumn label="颜色" :width="taskMaterials ? 220 : 90" :show-overflow-tooltip="taskMaterials"><template #default="{ row }">{{ colorValue(row) }}</template></ElTableColumn>
              <ElTableColumn label="单位" width="70" align="center"><template #default="{ row }">{{ issueQuantityUnit(row, pipeInRoots) }}</template></ElTableColumn>
              <ElTableColumn label="本订单需求" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.required_quantity) }}</template></ElTableColumn>
              <ElTableColumn label="本订单已领取" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.internal_issued_quantity) }}</template></ElTableColumn>
              <ElTableColumn label="本订单已外发" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.outsourcing_issued_quantity) }}</template></ElTableColumn>
              <ElTableColumn label="本订单待审核" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.pending_issue_quantity || '0') }}</template></ElTableColumn>
              <ElTableColumn label="本次可领" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.max_issue_quantity) }}</template></ElTableColumn>
            </template>
          </ElTable>
        </section>
      </div>
      <template #footer>
        <span v-if="taskSewing || taskAssembly || (picker === 'SEMI' && colors.size > 1)" class="picker-tip" :class="{ 'sewing-summary': taskSewing }">{{ pickerSummary }}</span>
        <span v-else-if="!useReferenceSets" class="picker-tip">只需选择物料并填写领取数量，系统按合格可用库存自动分配。</span>
        <ElButton type="primary" :disabled="sewingColors && !draftColors.length" @click="completeSelection">{{ picker === 'SEMI' ? '加入本次领料' : '完成选择' }}</ElButton>
      </template>
    </AppWindowDialog>
  </div>
</template>

<style scoped lang="scss">
@use '@/styles/materialIssueTables';
@include materialIssueTables.partition-layout;
.selector-filters { flex-wrap: wrap; }
.selector-content > section { min-width: 0; }
.section-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 18px; margin-bottom: 8px; }
.section-heading :deep(.el-select) { width: 180px; }
.section-heading h3, .selected-heading h3 { margin: 0; font-size: 16px; color: var(--erp-color-text-primary); }
.selected-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; padding: 8px 18px; }
.partition-empty { padding: 16px; text-align: center; color: var(--erp-color-text-secondary); }
.color-filter { display: flex; align-items: center; gap: 12px; min-width: 0; }
.color-filter > span { white-space: nowrap; }
.color-filter :deep(.el-radio-button__inner) { max-width: 26em; overflow: hidden; text-overflow: ellipsis; }
.partition header > .raw-actions { align-items: center; flex-wrap: wrap; gap: 12px; }
.partition header span, .partition-note, .picker-tip { font-size: 12px; color: var(--erp-color-text-secondary); }
.partition-note { padding: 12px 18px; background: var(--erp-color-subtle); border-top: 1px solid var(--erp-color-border-subtle); line-height: 20px; }
small { display: block; font-size: 12px; color: var(--erp-color-text-secondary); line-height: 20px; }
.partition :deep(.pipe-length-cell .cell), .selector-content :deep(.pipe-length-cell .cell) { white-space: nowrap; }
.quantity-input.is-rule-error :deep(.el-input__wrapper) { box-shadow: 0 0 0 1px var(--erp-color-danger) inset; }
.quantity-input.is-assistant-filled :deep(.el-input__wrapper) { background: var(--erp-color-warning-soft); }
.quantity-input.is-rule-error :deep(.el-input__inner) { color: var(--erp-color-danger); }
:global(.material-issue-rule-tooltip.el-popper.is-light) { max-width: 280px; padding: 7px 10px; border-color: var(--erp-color-danger-border); background: var(--erp-color-danger-soft); color: var(--erp-color-danger); font-size: 12px; line-height: 18px; }
:global(.material-issue-rule-tooltip.el-popper.is-light .el-popper__arrow::before) { border-color: var(--erp-color-danger-border); background: var(--erp-color-danger-soft); }
.picker-tip { margin-right: auto; }
.picker-tip.sewing-summary { padding-right: 12px; }
</style>
