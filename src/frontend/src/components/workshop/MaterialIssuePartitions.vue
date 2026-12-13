<script setup lang="ts">
import { computed, ref } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import BomAttributesTooltip from '@/components/common/BomAttributesTooltip.vue'
import type { MaterialRequirement, MaterialIssueBatch } from '@/types/materialIssue'
import { decimalUnits } from '@/utils/outsourcingQuantities'
import { isRawIssuePipe, issueLineQuantityText, issuePipeLengthText, issuePipePlan, issueQuantityError, issueQuantityText, issueQuantityUnit, issueSelectedQuantityError, issueSetQuantity } from '@/utils/materialIssueQuantities'
import { materialAttributeFields } from '@/utils/materialAttributes'

const props = withDefaults(defineProps<{
  requirements: MaterialRequirement[]
  selected: Record<string, string>
  allocations: Record<string, MaterialIssueBatch[]>
  taskPackaging?: boolean
  showSemiPartition?: boolean
  showPipeDeductionColumns?: boolean
  pipeInRoots?: boolean
  useReferenceSets?: boolean
  referenceSets?: number | null
}>(), {
  showSemiPartition: true,
  showPipeDeductionColumns: true,
  pipeInRoots: false,
  referenceSets: null,
})
const picker = ref<'RAW' | 'SEMI'>('RAW')
const visible = ref(false)
const search = ref('')
const draftSelectedIds = ref<Set<string>>(new Set())
const processingStatus = ref('')
const raw = computed(() => chosen('RAW'))
const semi = computed(() => chosen('SEMI'))
const hasPublicSemi = computed(() => props.requirements.some(row => row.line_type === 'SEMI' && row.stock_mode === 'PUBLIC_V2'))
const statusOptions = ['已喷塑', '未喷塑']
const processingStatusLabel = (row: MaterialRequirement) => {
  if (row.processing_status) return row.processing_status
  const snapshot = row.conversion_snapshot as unknown as { public_identity?: { identity_snapshot?: { completed_craft?: { code?: string } } } }
  const code = snapshot?.public_identity && typeof snapshot.public_identity === 'object'
    ? snapshot.public_identity.identity_snapshot?.completed_craft?.code
    : ''
  if (code === 'POWDER_COATING' || row.completed_craft?.includes('喷塑')) return '已喷塑'
  if (code === 'METAL' || row.completed_craft?.includes('金工')) return '未喷塑'
  return row.completed_craft || '—'
}
const pickerRows = computed(() => props.requirements.filter(row => row.line_type === picker.value
  && (picker.value !== 'RAW' || !props.pipeInRoots || isRawIssuePipe(row))))
const candidates = computed(() => pickerRows.value.filter(r =>
  (picker.value !== 'SEMI' || (decimalUnits(String(r.available_stock ?? '0')) || 0n) > 0n
    || (decimalUnits(String(r.direct_available_quantity ?? '0')) || 0n) > 0n)
  && (!processingStatus.value || processingStatusLabel(r) === processingStatus.value)
  && `${r.material_name} ${(r.part_names || []).join(' ')} ${r.conversion_snapshot?.part_name || ''} ${r.material || ''} ${r.specification} ${r.color}`.includes(search.value)))
const pipeRows = computed(() => raw.value.filter(isRawIssuePipe))
const showPipeDeduction = computed(() => !props.pipeInRoots && props.showPipeDeductionColumns && pipeRows.value.length > 0)
const rootPipe = (row: MaterialRequirement) => props.pipeInRoots && isRawIssuePipe(row)
const rawQuantity = (row: MaterialRequirement, value: string) => issueLineQuantityText(value, row, props.pipeInRoots)

function focusNextQuantity(event: KeyboardEvent) {
  const { target, currentTarget } = event
  if (!(target instanceof HTMLInputElement) || !(currentTarget instanceof HTMLElement)) return
  if (event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const inputs = Array.from(currentTarget.querySelectorAll<HTMLInputElement>('.quantity-input input:not([readonly]):not(:disabled)'))
  const index = inputs.indexOf(target)
  const next = index === -1 ? undefined : inputs[index + 1]
  if (!next) return

  event.preventDefault()
  next.focus()
}

const name = (r: MaterialRequirement) => r.conversion_snapshot?.part_name || r.material_name
const partNames = (r: MaterialRequirement) => r.material_catalog_id && r.conversion_snapshot?.public_bom_snapshot?.line?.part_name
  ? r.conversion_snapshot.public_bom_snapshot.line.part_name : r.part_names?.length ? r.part_names.join('、') : (r.conversion_snapshot?.part_name || '—')
const attributeFields = (r: MaterialRequirement) => r.material_catalog_id ? materialAttributeFields(r) : r.bom_attributes || []
const attributeValue = (r: MaterialRequirement, keys: string[], fallback = '') => {
  const field = attributeFields(r).find(item => keys.includes(item.key) && String(item.value || '').trim())
  return field?.value || fallback || '—'
}
const materialValue = (r: MaterialRequirement) => attributeValue(r, ['material'], r.material || '')
const specificationValue = (r: MaterialRequirement) => attributeValue(r, ['specification'], r.specification || '')
const colorValue = (r: MaterialRequirement, preferActual = false) => {
  if (preferActual && String(r.color || '').trim()) return r.color
  return attributeValue(r, ['color', 'hardware_color', 'plastic_color', 'fabric_color_name', 'accessory_color', 'packaging_color'], r.color || '')
}
const tooltipKeys = ['part_name', 'material', 'specification', 'hardware_color', 'plastic_color', 'fabric_color_name', 'accessory_color', 'packaging_color']
function chosen(type: string) { return props.requirements.filter(r => r.line_type === type && r.requirement_id in props.selected) }
function open(type: 'RAW' | 'SEMI') {
  picker.value = type
  search.value = ''
  processingStatus.value = ''
  draftSelectedIds.value = new Set(pickerRows.value
    .filter(row => row.requirement_id in props.selected)
    .map(row => row.requirement_id))
  visible.value = true
}
function setDraftSelected(row: MaterialRequirement, checked: boolean) {
  const next = new Set(draftSelectedIds.value)
  if (checked) next.add(row.requirement_id)
  else next.delete(row.requirement_id)
  draftSelectedIds.value = next
}
function addCandidate(row: MaterialRequirement) { setDraftSelected(row, !draftSelectedIds.value.has(row.requirement_id)) }
function completeSelection() {
  for (const row of pickerRows.value) {
    const id = row.requirement_id
    if (!draftSelectedIds.value.has(id)) {
      if (id in props.selected) remove(row)
      continue
    }
    if (props.useReferenceSets) {
      if (!(id in props.selected)) props.selected[id] = issueSetQuantity(row, props.referenceSets) ?? ''
    } else if (!props.selected[id]) props.selected[id] = '0'
  }
  visible.value = false
}
function remove(row: MaterialRequirement) { delete props.selected[row.requirement_id]; delete props.allocations[row.requirement_id] }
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
const quantityPlaceholder = (row: MaterialRequirement) =>
  props.useReferenceSets && props.referenceSets && row.quantity_per_set == null ? '缺单套用量，手填' : ''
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
  <div class="issue-partitions" @keydown.down="focusNextQuantity">
    <section class="mi-surface partition" data-testid="raw-partition">
      <header>
        <div><h2>{{ taskPackaging ? '整单包材明细' : '原材料领料' }}</h2><span v-if="pipeInRoots && pipeRows.length">管材按整根领取</span><span v-else-if="showPipeDeduction">管材按支申请，按整根扣库</span></div>
        <div class="raw-actions">
          <ElButton @click="open('RAW')">{{ taskPackaging ? '＋ 选择包材' : '＋ 添加原材料' }}</ElButton>
          <slot name="order-quantity" />
        </div>
      </header>
      <ElTable class="erp-table-editor scroll-actions-table" :data="raw" border :empty-text="taskPackaging ? '当前任务和车间暂无可领包材' : '请选择本产品、本车间的原材料'"  row-key="requirement_id">
         <ElTableColumn label="品名" min-width="150" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
         <ElTableColumn label="部位" min-width="130" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
         <ElTableColumn label="材质" min-width="120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
         <ElTableColumn label="规格" min-width="170" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
        <template v-if="pipeInRoots && pipeRows.length">
          <ElTableColumn label="原管长度" width="112" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template></ElTableColumn>
          <ElTableColumn label="切割长度" width="128" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template></ElTableColumn>
        </template>
         <ElTableColumn label="颜色" width="100"><template #default="{ row }">{{ colorValue(row) }}</template></ElTableColumn>
        <ElTableColumn label="单位" width="70" align="center"><template #default="{ row }">{{ issueQuantityUnit(row, pipeInRoots) }}</template></ElTableColumn>
        <ElTableColumn label="本订单需求" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.required_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单已领取" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.internal_issued_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单已外发" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.outsourcing_issued_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="本订单待审核" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.pending_issue_quantity || '0') }}</template></ElTableColumn>
        <ElTableColumn label="本次可领" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.max_issue_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="库区" min-width="105" show-overflow-tooltip><template #default="{ row }">{{ zoneNames(row).join('、') || '—' }}</template></ElTableColumn>
        <ElTableColumn label="申请数量" width="160" align="center" :fixed="showPipeDeduction ? false : 'right'"><template #default="{ row }"><ElTooltip :visible="useReferenceSets ? undefined : Boolean(quantityRuleError(row))" :disabled="!quantityRuleError(row)" placement="bottom" effect="light" popper-class="material-issue-rule-tooltip" :show-after="0" :hide-after="0" :teleported="true"><template #content><span role="alert">{{ quantityRuleError(row) }}</span></template><ElInput v-model="selected[row.requirement_id]" class="quantity-input" :placeholder="quantityPlaceholder(row)" :class="{ 'is-rule-error': Boolean(quantityRuleError(row)) }" :aria-invalid="Boolean(quantityRuleError(row))" :aria-label="`${name(row)}申请数量`" :inputmode="rootPipe(row) ? 'numeric' : undefined"><template v-if="rootPipe(row)" #suffix>根</template></ElInput></ElTooltip></template></ElTableColumn>
        <ElTableColumn v-if="showPipeDeduction" label="每根切割" width="110"><template #default="{ row }">{{ isRawIssuePipe(row) ? `${row.conversion_snapshot?.pieces_per_bar} 支` : '—' }}</template></ElTableColumn>
        <ElTableColumn v-if="showPipeDeduction" label="预计扣根数" width="115"><template #default="{ row }">{{ isRawIssuePipe(row) ? `${plan(row).bars} 根` : '—' }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="72" fixed="right"><template #default="{ row }"><ElButton link type="danger" @click="remove(row)">移除</ElButton></template></ElTableColumn>
      </ElTable>
      <div v-if="showPipeDeduction" class="partition-note"><b>换算规则</b>　申请支数 ÷ 每根切割支数 = 整根数。系统按相同物料和规格的合格库存自动分配。</div>
    </section>
    <section v-if="showSemiPartition" class="mi-surface partition" data-testid="semi-partition">
      <header><div><h2>裁片与部位半成品领料</h2><span>管材按支，裁片和部位按各行单位领取</span></div><ElButton @click="open('SEMI')">＋ 添加半成品</ElButton></header>
      <ElTable class="erp-table-editor scroll-actions-table" :data="semi" border empty-text="本次尚未选择裁片或部位半成品" row-key="requirement_id">
        <ElTableColumn v-if="requirements.some(row => row.direct_available_quantity !== undefined)" label="来源" width="165"><template #default="{ row }"><ElSelect v-if="row.direct_available_quantity !== undefined" :model-value="row.source_kind || 'STOCK'" :aria-label="`${row.material_name}领料来源`" @update:model-value="row.source_kind = $event"><ElOption label="库存领料" value="STOCK" /><ElOption label="裁剪车间直交" value="CUTTING_DIRECT" /></ElSelect><span v-else>库存领料</span></template></ElTableColumn>
         <ElTableColumn label="半成品 / 部位" min-width="180"><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
         <ElTableColumn label="材质" min-width="120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
         <ElTableColumn label="规格" min-width="170" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
         <ElTableColumn label="颜色" width="100" show-overflow-tooltip><template #default="{ row }">{{ colorValue(row, true) }}</template></ElTableColumn>
        <ElTableColumn label="加工状态" width="110"><template #default="{ row }">{{ processingStatusLabel(row) }}</template></ElTableColumn>
        <ElTableColumn label="库区" min-width="140" show-overflow-tooltip><template #default="{ row }">{{ row.source_kind === 'CUTTING_DIRECT' ? '裁剪车间直交' : row.warehouse_zone || '—' }}</template></ElTableColumn>
        <template v-if="hasPublicSemi">
          <ElTableColumn label="本订单需求" width="110"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.required_quantity) : '—' }}</template></ElTableColumn>
          <ElTableColumn label="本订单已领取" width="120"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.internal_issued_quantity) : '—' }}</template></ElTableColumn>
          <ElTableColumn label="本订单待审核" width="120"><template #default="{ row }">{{ row.stock_mode === 'PUBLIC_V2' ? issueQuantityText(row.pending_issue_quantity || '0') : '—' }}</template></ElTableColumn>
        </template>
        <ElTableColumn v-if="!hasPublicSemi" label="合格库存" width="130"><template #default="{ row }">{{ issueQuantityText(row.available_stock) }} {{ row.unit }}</template></ElTableColumn>
        <ElTableColumn v-if="hasPublicSemi" label="本次可领" width="110"><template #default="{ row }">{{ issueQuantityText(row.source_kind === 'CUTTING_DIRECT' ? row.direct_available_quantity : row.max_issue_quantity) }} {{ row.unit }}</template></ElTableColumn>
        <ElTableColumn :label="hasPublicSemi ? '预计库存结余' : '预计结余'" width="130"><template #default="{ row }">{{ remainder(row) }} {{ row.source_kind === 'CUTTING_DIRECT' ? '' : row.unit }}</template></ElTableColumn>
        <ElTableColumn label="申请数量" width="160" align="center" :fixed="showPipeDeduction ? false : 'right'"><template #default="{ row }"><ElTooltip :visible="useReferenceSets ? undefined : Boolean(quantityRuleError(row))" :disabled="!quantityRuleError(row)" placement="bottom" effect="light" popper-class="material-issue-rule-tooltip" :show-after="0" :hide-after="0" :teleported="true"><template #content><span role="alert">{{ quantityRuleError(row) }}</span></template><ElInput v-model="selected[row.requirement_id]" class="quantity-input" :placeholder="quantityPlaceholder(row)" :class="{ 'is-rule-error': Boolean(quantityRuleError(row)) }" :aria-invalid="Boolean(quantityRuleError(row))" :aria-label="`${row.material_name}半成品申请数量`" inputmode="numeric"><template #suffix>{{ row.unit }}</template></ElInput></ElTooltip></template></ElTableColumn>
        <ElTableColumn label="操作" width="72" fixed="right"><template #default="{ row }"><ElButton link type="danger" @click="remove(row)">移除</ElButton></template></ElTableColumn>
      </ElTable>
    </section>
    <AppWindowDialog v-model="visible" :title="taskPackaging ? '选择整单包材' : picker === 'RAW' ? '添加原材料' : '添加裁片或部位半成品'" :width="1680">
      <div class="selector-content">
        <div class="selector-filters">
          <ElInput v-model="search" clearable placeholder="搜索物料、部位、规格或颜色" aria-label="搜索可领材料" />
          <ElSelect v-if="picker === 'SEMI'" v-model="processingStatus" placeholder="加工状态：全部" aria-label="加工状态筛选" clearable>
            <ElOption label="加工状态：全部" value="" />
            <ElOption v-for="status in statusOptions" :key="status" :label="status" :value="status" />
          </ElSelect>
          <ElButton v-if="picker === 'SEMI'" type="primary">查询</ElButton>
        </div>
      <ElTable :data="candidates" class="candidate-table" border max-height="540" row-key="requirement_id" empty-text="当前范围没有可领库存或材料" :row-class-name="({ row }: { row: MaterialRequirement }) => draftSelectedIds.has(row.requirement_id) ? 'is-picked' : ''" @row-click="addCandidate">
        <template v-if="picker === 'SEMI'">
           <ElTableColumn label="部位" width="120" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
           <ElTableColumn label="材质" width="156" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
           <ElTableColumn label="规格" width="120" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
           <ElTableColumn label="颜色" min-width="240" show-overflow-tooltip><template #default="{ row }">{{ colorValue(row, true) }}</template></ElTableColumn>
          <ElTableColumn label="加工状态" width="110"><template #default="{ row }">{{ processingStatusLabel(row) }}</template></ElTableColumn>
          <ElTableColumn label="公共可用" width="120" align="center"><template #default="{ row }">{{ issueQuantityText(row.available_stock) }} {{ row.unit }}</template></ElTableColumn>
          <ElTableColumn v-if="requirements.some(row => row.direct_available_quantity !== undefined)" label="车间可直交" width="120"><template #default="{ row }">{{ row.direct_available_quantity === undefined ? '—' : `${issueQuantityText(row.direct_available_quantity)} ${row.unit}` }}</template></ElTableColumn>
          <ElTableColumn label="操作" width="90" align="center"><template #default="{ row }"><ElButton size="small" :type="draftSelectedIds.has(row.requirement_id) ? 'success' : 'primary'" @click.stop="addCandidate(row)">{{ draftSelectedIds.has(row.requirement_id) ? '已添加' : '添加' }}</ElButton></template></ElTableColumn>
        </template>
        <template v-else>
          <ElTableColumn width="52" align="center" header-align="center"><template #header><ElCheckbox :model-value="draftSelectedIds.size === candidates.length && candidates.length > 0" aria-label="选择材料" @change="(value: boolean | string | number) => candidates.forEach(row => setDraftSelected(row, Boolean(value)))" @click.stop /></template><template #default="{ row }"><ElCheckbox :model-value="draftSelectedIds.has(row.requirement_id)" :aria-label="`选择${name(row)}`" @change="(value: boolean | string | number) => setDraftSelected(row, Boolean(value))" @click.stop /></template></ElTableColumn>
           <ElTableColumn label="品名" min-width="145" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ row.material_name }}</BomAttributesTooltip></template></ElTableColumn>
           <ElTableColumn label="部位" min-width="125" show-overflow-tooltip><template #default="{ row }"><BomAttributesTooltip :fields="attributeFields(row)" :hide-keys="tooltipKeys">{{ partNames(row) }}</BomAttributesTooltip></template></ElTableColumn>
           <ElTableColumn label="材质" min-width="120" show-overflow-tooltip><template #default="{ row }">{{ materialValue(row) }}</template></ElTableColumn>
           <ElTableColumn label="规格" min-width="165" show-overflow-tooltip><template #default="{ row }">{{ specificationValue(row) }}</template></ElTableColumn>
          <template v-if="pipeInRoots">
            <ElTableColumn label="原管长度" width="112" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'raw_bar_length_m') }}</template></ElTableColumn>
            <ElTableColumn label="切割长度" width="128" align="center" class-name="pipe-length-cell"><template #default="{ row }">{{ issuePipeLengthText(row, 'cutting_length_mm') }}</template></ElTableColumn>
          </template>
           <ElTableColumn label="颜色" width="90"><template #default="{ row }">{{ colorValue(row) }}</template></ElTableColumn>
          <ElTableColumn label="单位" width="70" align="center"><template #default="{ row }">{{ issueQuantityUnit(row, pipeInRoots) }}</template></ElTableColumn>
          <ElTableColumn label="本订单需求" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.required_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="本订单已领取" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.internal_issued_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="本订单已外发" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.outsourcing_issued_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="本订单待审核" width="120" align="center"><template #default="{ row }">{{ rawQuantity(row, row.pending_issue_quantity || '0') }}</template></ElTableColumn>
          <ElTableColumn label="本次可领" width="110" align="center"><template #default="{ row }">{{ rawQuantity(row, row.max_issue_quantity) }}</template></ElTableColumn>
        </template>
      </ElTable>
      </div>
      <template #footer><span v-if="!useReferenceSets" class="picker-tip">只需选择物料并填写领取数量，系统按合格可用库存自动分配。</span><ElButton type="primary" @click="completeSelection">{{ picker === 'SEMI' ? '加入本次领料' : '完成选择' }}</ElButton></template>
    </AppWindowDialog>
  </div>
</template>

<style scoped lang="scss">
.issue-partitions { display: grid; gap: 16px; }
.partition { overflow: hidden; background: var(--erp-color-subtle); border: 1px solid var(--erp-color-border); border-radius: 6px; }
.partition header { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; gap: 16px; }
.partition header > div { display: flex; align-items: baseline; gap: 18px; }
.partition header > .raw-actions { align-items: center; flex-wrap: wrap; gap: 12px; }
h2 { margin: 0; font-size: 18px; color: var(--erp-color-text-primary); }
.partition header span, .partition-note, .picker-tip { font-size: 12px; color: var(--erp-color-text-secondary); }
.partition-note { padding: 12px 18px; background: var(--erp-color-subtle); border-top: 1px solid var(--erp-color-border-subtle); line-height: 20px; }
small { display: block; font-size: 12px; color: var(--erp-color-text-secondary); line-height: 20px; }
.partition :deep(.el-table th.el-table__cell), .selector-content :deep(.el-table th.el-table__cell) { background: var(--erp-table-header-fill); color: var(--erp-table-header-text); height: 44px; padding: 0; font-weight: 500; }
.partition :deep(.el-table td.el-table__cell), .selector-content :deep(.candidate-table td.el-table__cell) { height: 40px; padding: 0; }
.partition :deep(.pipe-length-cell .cell), .selector-content :deep(.pipe-length-cell .cell) { white-space: nowrap; }
.selector-content { display: grid; gap: 12px; }
.selector-content :deep(.candidate-table .el-table__body tr) { cursor: pointer; }
.selector-filters { display: flex; align-items: center; gap: 12px; }
.selector-filters :deep(.el-input) { width: 370px; }
.selector-filters :deep(.el-select) { width: 180px; }
.selector-filters :deep(.el-input__wrapper), .selector-filters :deep(.el-select__wrapper), .selector-filters :deep(.el-button) { min-height: 32px; height: 32px; }
.quantity-input :deep(.el-input__inner) { text-align: center; }
.quantity-input.is-rule-error :deep(.el-input__wrapper) { box-shadow: 0 0 0 1px var(--erp-color-danger) inset; }
.quantity-input.is-rule-error :deep(.el-input__inner) { color: var(--erp-color-danger); }
:global(.material-issue-rule-tooltip.el-popper.is-light) { max-width: 280px; padding: 7px 10px; border-color: var(--erp-color-danger-border); background: var(--erp-color-danger-soft); color: var(--erp-color-danger); font-size: 12px; line-height: 18px; }
:global(.material-issue-rule-tooltip.el-popper.is-light .el-popper__arrow::before) { border-color: var(--erp-color-danger-border); background: var(--erp-color-danger-soft); }
.selector-content :deep(.candidate-table .el-table__body tr.is-picked > td.el-table__cell) { background: var(--erp-color-selected); }
.selector-content :deep(.candidate-table .el-table__body tr.is-picked:hover > td.el-table__cell) { background: var(--erp-color-selected); }
.picker-tip { margin-right: auto; }
</style>
