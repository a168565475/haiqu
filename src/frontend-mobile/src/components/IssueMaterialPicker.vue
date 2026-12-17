<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Button as VanButton, Icon as VanIcon, Popup as VanPopup } from 'vant'
import type { MaterialRequirement } from '@/types/materialIssue'
import { assemblySection, assemblySections, issueLineQuantityText, materialCardIdentity } from '@/utils/materialQuantities'

const props = defineProps<{ rows: MaterialRequirement[]; selected: Record<string, string>; pipeInRoots: boolean; taskPackaging?: boolean; taskCutting?: boolean; taskWithSemi?: boolean; taskSewing?: boolean; referenceColorId?: string }>()
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ confirm: [ids: Set<string>, colorId: string] }>()
const picked = ref(new Set<string>())
const groups = computed(() => ({ RAW: props.taskSewing ? '辅料' : '原材料', SEMI: props.taskSewing ? '裁片' : '半成品' }))
const group = ref<MaterialRequirement['line_type']>('RAW')
const colorId = ref('')
const showColors = ref(false)
const assembly = computed(() => props.taskWithSemi && !props.taskSewing)
const sewingColors = computed(() => props.taskSewing && props.rows.some(row => row.product_color_options?.length))
const semiRows = computed(() => props.rows.filter(row => row.line_type === 'SEMI'))
const pickerSummary = computed(() => {
  const count = picked.value.size
  if (!props.taskSewing) return `已选 ${count} 项`
  const pieces = semiRows.value.filter(row => picked.value.has(row.requirement_id)).length
  return `辅料 ${count - pieces} 项 · 裁片 ${pieces} 项`
})
const availableSemi = computed(() => semiRows.value.filter(row =>
  !props.taskWithSemi || Number(row.available_stock) > 0 || Number(row.direct_available_quantity) > 0 || row.requirement_id in props.selected
))
const colors = computed(() => {
  const options = new Map<string, string>()
  for (const row of props.rows) {
    if (assembly.value && assemblySection(row) !== 'SEWN_PART') continue
    if (sewingColors.value) {
      for (const option of row.product_color_options ?? []) options.set(option.id, option.label)
    } else if (row.product_color_option) {
      options.set(row.product_color_option.id, row.product_color_option.label)
    }
  }
  return options
})
function matchesColor(row: MaterialRequirement) {
  return sewingColors.value ? row.product_color_options?.some(option => option.id === colorId.value)
    : !row.product_color_option || row.product_color_option.id === colorId.value
}
const rowsInGroup = computed(() => (group.value === 'RAW'
  ? props.rows.filter(row => row.line_type === 'RAW') : availableSemi.value).filter(matchesColor))
const sections = computed(() => {
  if (assembly.value && group.value === 'RAW' && rowsInGroup.value.some(row => row.section_code === 'PACKAGING')) {
    return assemblySections(rowsInGroup.value)
  }
  if (!assembly.value || group.value !== 'SEMI') return [{ key: group.value, label: '', rows: rowsInGroup.value }]
  return assemblySections(availableSemi.value).map(section => section.key === 'SEWN_PART'
    ? { ...section, rows: section.rows.filter(matchesColor) } : section)
})
function chooseColor(id: string) {
  colorId.value = id
  showColors.value = false
}
function confirmSelection() {
  emit('confirm', picked.value, sewingColors.value ? colorId.value : '')
  if (props.taskSewing && group.value === 'RAW' && availableSemi.value.some(matchesColor)) {
    group.value = 'SEMI'
    showColors.value = false
  } else show.value = false
}

function pickerDetails(row: MaterialRequirement) {
  if (assembly.value && row.line_type === 'SEMI') {
    const { specification, description } = materialCardIdentity(row)
    return [description, specification, row.processing_status || row.completed_craft, row.warehouse_zone].filter(Boolean).join(' · ')
  }
  const attributes = row.material_selection_snapshot?.attributes
  if ((props.taskCutting || props.taskWithSemi) && row.section_code !== 'PACKAGING' && attributes) {
    const details = Object.entries(attributes).filter(([key]) => key !== 'color').map(([, value]) => value)
    return [row.material_number, row.color, ...details].filter(Boolean).join(' · ')
  }
  return [row.material_number, row.specification, row.color, row.parent_part_name, row.completed_craft, row.warehouse_zone].filter(Boolean).join(' · ')
}

watch(show, open => {
  if (open) {
    picked.value = new Set(Object.keys(props.selected))
    group.value = props.rows.some(row => row.line_type === 'RAW') ? 'RAW' : props.rows[0]?.line_type || 'RAW'
    const colored = availableSemi.value.filter(row => row.product_color_option && (!assembly.value || assemblySection(row) === 'SEWN_PART'))
    const chosenColor = colored.find(row => picked.value.has(row.requirement_id))
      ?? colored.find(row => Number(row.max_issue_quantity) > 0 || Number(row.direct_available_quantity) > 0)
    colorId.value = sewingColors.value && colors.value.size > 1
      ? props.referenceColorId || ''
      : chosenColor?.product_color_option?.id ?? colors.value.keys().next().value ?? ''
    showColors.value = Boolean(sewingColors.value && colors.value.size > 1 && !colorId.value)
  } else showColors.value = false
}, { immediate: true })
</script>

<template>
  <VanPopup v-model:show="show" position="bottom" round teleport="body" safe-area-inset-bottom close-on-popstate
    class="issue-material-picker" role="dialog" aria-label="选择领料物料" aria-modal="true" @keydown.esc="show = false">
    <header><h2>{{ taskPackaging ? '选择整单包材' : taskCutting ? '选择裁剪原材料' : taskSewing ? '选择' + groups[group] : '选择领料物料' }}</h2><button type="button" @click="show = false">取消</button></header>
    <div v-if="!taskPackaging && !taskCutting" class="picker-tabs" role="tablist" aria-label="物料类别">
      <button v-for="(name, key) in groups" :key="key" type="button" role="tab" :aria-selected="group === key"
        @click="group = key">{{ name }}</button>
    </div>
    <button v-if="sewingColors" type="button" class="picker-color-select" :disabled="colors.size === 1"
      aria-label="选择领料产品颜色" :aria-expanded="showColors" @click="showColors = !showColors">
      <span>产品颜色</span><span>{{ colors.get(colorId) || '请选择产品颜色' }} <VanIcon v-if="colors.size > 1" :name="showColors ? 'arrow-up' : 'arrow-down'" /></span>
    </button>
    <div v-if="showColors" class="picker-options" role="radiogroup" aria-label="领料产品颜色">
      <label v-for="[id, label] in colors" :key="id">
        <input type="radio" name="issue-product-color" :checked="colorId === id" :value="id" @click="chooseColor(id)">
        <strong>{{ label }}</strong>
      </label>
    </div>
    <div v-else :key="assembly ? group : group + colorId" class="picker-options" role="tabpanel" :aria-label="groups[group]">
      <p v-if="!sections.length">当前没有可选的{{ groups[group] }}</p>
      <section v-for="section in sections" :key="section.key" :data-section="section.key" :aria-label="section.label || undefined">
        <div v-if="section.label || (section.key === 'SEMI' && !sewingColors && colors.size > 1)" class="picker-heading">
          <h3 v-if="section.label">{{ section.label }}</h3>
          <div v-if="!sewingColors && (section.key === 'SEWN_PART' || section.key === 'SEMI') && colors.size > 1"
            class="picker-colors" role="group" :aria-label="(section.label || groups.SEMI) + '产品颜色'">
            <span>产品颜色</span>
            <button v-for="[id, label] in colors" :key="id" type="button" :aria-pressed="colorId === id" @click="colorId = id">{{ label }}</button>
          </div>
        </div>
        <label v-for="row in section.rows" :key="row.requirement_id" :data-in-stock="Number(row.max_issue_quantity) > 0 && !row.validation_errors.length"
          :data-parts="[row.material_name, ...(row.part_names || []), row.conversion_snapshot?.part_name].filter(Boolean).join(' ')">
          <input v-model="picked" type="checkbox" :value="row.requirement_id" :aria-label="`选择${row.material_name}`">
          <span>
            <strong>{{ row.material_name }}</strong>
            <small>{{ pickerDetails(row) }}</small>
          </span>
          <span class="picker-availability">
            <small>本次可领 {{ issueLineQuantityText(row.max_issue_quantity, row, pipeInRoots, true) }}</small>
            <small v-if="row.direct_available_quantity != null">可直交 {{ issueLineQuantityText(row.direct_available_quantity, row, pipeInRoots, true) }}</small>
          </span>
        </label>
        <p v-if="sewingColors && !colorId">请先选择产品颜色</p>
        <p v-else-if="!section.rows.length && sewingColors && group === 'RAW'">{{ colors.get(colorId) }}暂无可领的辅料</p>
        <p v-else-if="!section.rows.length && taskSewing && group === 'RAW'">本任务暂无可选的车缝辅料</p>
        <p v-else-if="!section.rows.length && group === 'SEMI' && colors.has(colorId)">{{ colors.get(colorId) }}暂无可领的{{ section.label || groups.SEMI }}</p>
        <p v-else-if="!section.rows.length">当前没有可选的{{ taskPackaging ? '包材' : groups[group] }}</p>
      </section>
    </div>
    <footer><span>{{ pickerSummary }}</span><VanButton type="primary" :disabled="sewingColors && !colorId" @click="confirmSelection">确认选择</VanButton></footer>
  </VanPopup>
</template>

<style scoped>
.issue-material-picker { width: min(100%, 640px); margin-inline: auto; right: 0; color: var(--mobile-text); }
header, footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 16px; }
h2 { margin: 0; font-size: 18px; }
header button, .picker-tabs button, .picker-colors button { min-height: 44px; border: 0; background: transparent; color: var(--mobile-muted); font: inherit; cursor: pointer; }
.picker-tabs { display: grid; grid-template-columns: 1fr 1fr; border-bottom: 1px solid var(--mobile-border); }
.picker-heading { display: flex; align-items: center; min-height: 44px; padding: 0 16px; gap: 14px; border-bottom: 1px solid var(--mobile-border); }
.picker-colors { display: flex; align-items: center; gap: 8px; overflow-x: auto; white-space: nowrap; }
.picker-colors span { color: var(--mobile-muted); font-size: 14px; }
.picker-color-select { display: flex; justify-content: space-between; align-items: center; gap: 12px; width: 100%; min-height: 44px; padding: 0 16px; border: 0; border-bottom: 1px solid var(--mobile-border); background: transparent; color: var(--mobile-primary); font: inherit; }
.picker-color-select span:first-child { color: var(--mobile-muted); white-space: nowrap; }
.picker-tabs [aria-selected=true], .picker-colors [aria-pressed=true] { font-weight: 600; color: var(--mobile-primary); box-shadow: inset 0 -2px var(--mobile-primary); }
.picker-options { max-height: 52dvh; overflow-y: auto; overscroll-behavior: contain; }
.picker-heading h3 { flex: none; margin: 0; font-size: 16px; font-weight: 600; }
.picker-options label { display: grid; grid-template-columns: 20px minmax(0, 1fr) fit-content(42%); align-items: center; gap: 12px; min-height: 48px; padding: 10px 16px; cursor: pointer; border-bottom: 1px solid var(--mobile-border); }
.picker-options input { width: 20px; height: 20px; margin: 0; accent-color: var(--mobile-primary); }
.picker-options label span { min-width: 0; overflow-wrap: anywhere; }
.picker-options small { display: block; color: var(--mobile-muted); }
.picker-availability { text-align: right; font-variant-numeric: tabular-nums; }
.picker-options p { padding: 12px 16px; color: var(--mobile-muted); }
footer { border-top: 1px solid var(--mobile-border); }
</style>
