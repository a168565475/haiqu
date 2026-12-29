<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { catalogOwnOptions } from '@/components/products/materialSelection'
import { materialCatalogError } from '@/api/materialCatalog'
import { addPackagingMaterialOption, fetchPackagingMaterial, fetchPackagingMaterialOptions, fetchPackagingMaterials, writePackagingRequirement } from '@/api/purchaseGroups'
import type { MaterialCatalogOptions, MaterialCatalogSummary, VersionedMaterialCatalog } from '@/types/materialCatalog'
import type { PackagingRequirementInput, PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup'
import { compactDecimal } from '@/utils/compactDecimal'
import { sameWriting } from '@/utils/materialWriting'
import { materialAttributeText } from '@/utils/materialAttributes'
import { canKeepQuantity, defaultPackagingUnits, taskPackagingSuggestion } from './packagingRequirementQuantity'

const props = defineProps<{
  operation: Exclude<PackagingRequirementInput['operation'], 'separate'>; groups: PurchaseGroup[]; sourceGroups?: PurchaseGroup[]; pageGroupIds: string[]; sessionId: string; etag: string
  group?: PurchaseGroup; line?: PurchaseGroupProgressLine; lines?: PurchaseGroupProgressLine[]
  /** 只给这张任务单加这一类包材，存完就关 */
  taskId?: string; kind?: { name: string; keywords: string[]; excluded: string[] }
}>()
const emit = defineEmits<{ close: []; saved: [page: { groups: PurchaseGroup[]; sourceGroups?: PurchaseGroup[]; etag: string }] }>()
const isSkip = props.operation === 'skip'
const title = { add: props.kind ? `新增包材 · ${props.kind.name}` : '新增包材', adjust: '调整包材', skip: '无需采购' }[props.operation]
const source = props.line?.source_snapshot
const originalRows = props.lines ?? (props.line ? [props.line] : [])
const bomSuggestion = computed(() => {
  let line = props.line
  while (line?.source_snapshot.packaging_replaces_line_id) {
    const parentId = line.source_snapshot.packaging_replaces_line_id
    line = props.group?.progress.lines.find(row => row.id === parentId)
  }
  return line && line !== props.line && line.source_snapshot.packaging_origin !== 'MANUAL' ? line.source_snapshot : undefined
})
const savedSelection = source?.material_selection_snapshot
const originalSelection = savedSelection?.schema_version === 1 ? savedSelection : undefined
const finishedTasks = ref(new Set<string>())
const tasks = computed(() => [...new Map(props.groups.map(g => [g.production_task_id, g.production_task_number_snapshot]))]
  .filter(([id]) => !finishedTasks.value.has(id)))
const selectedTask = ref(props.group?.production_task_id || props.taskId || tasks.value[0]?.[0] || '')
const saveLabel = computed(() => {
  if (isSkip) return '确认无需采购'
  return props.operation === 'add' && !props.taskId && tasks.value.length > 1 ? '保存并新增下一个' : '保存需求'
})
const taskGroups = computed(() => props.groups.filter(group => group.production_task_id === selectedTask.value))
const selectedGroup = computed(() => props.group ?? taskGroups.value[0])
const productQuantities = computed(() => new Map((props.sourceGroups ?? props.groups)
  .filter(group => group.production_task_id === selectedTask.value).flatMap(group =>
  (group.products ?? (group.product ? [group.product] : [])).map(product =>
    [product.product_line_id, product.order_quantity] as const))))
const summaries = ref<MaterialCatalogSummary[]>([])
const ofKind = (name: string) => !!props.kind?.keywords.some(word => name.includes(word)) && !props.kind.excluded.some(word => name.includes(word))
/** 这一类的品名排前面 */
const materialChoices = computed(() => !props.kind ? summaries.value : [...summaries.value].sort((a, b) => Number(ofKind(b.name)) - Number(ofKind(a.name))))
const definitions = ref<MaterialCatalogOptions>()
const catalog = ref<VersionedMaterialCatalog>()
const materialId = ref('')
const attributes = ref<Record<string, string>>({})
const unitId = ref('')
const keepQuantity = ref('')
const unitsPerBox = ref(defaultPackagingUnits(originalRows))
const quantity = ref('')
const quantityEdited = ref(false)
const suggestion = computed(() => taskPackagingSuggestion(originalRows, productQuantities.value, keepQuantity.value, unitsPerBox.value))
watch(suggestion, value => { if (!quantityEdited.value) quantity.value = value }, { immediate: true })
const fields = computed(() => definitions.value?.categories.find(c => c.key === 'PACKAGING')?.templates
  .find(t => t.key === catalog.value?.data.template_key)?.fields.filter(f => f.kind !== 'unit' && !['box_type', 'model', 'printing'].includes(f.key)) || [])
const choices = computed(() => catalog.value ? catalogOwnOptions(catalog.value.data, 'BASE') : undefined)
function availableValues(key: string) {
  const values = choices.value?.values.filter(option => option.field_key === key).map(option => option.value) || []
  if (props.operation === 'adjust' && originalSelection && originalSelection.catalog_id === materialId.value) {
    const savedValue = originalSelection.attributes[key]
    if (savedValue && !values.includes(savedValue)) values.push(savedValue)
  }
  return values
}
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const positive = (v: string) => /^\d+(?:\.\d{1,4})?$/.test(v.trim()) && Number(v) > 0
const haveSpec = computed(() => !!(catalog.value?.data.template_key === 'PACKAGING_GENERAL'
  ? attributes.value.specification : attributes.value.size))
const ready = computed(() => selectedGroup.value && (isSkip || (catalog.value && haveSpec.value && unitId.value && positive(quantity.value)
  && (!unitsPerBox.value || positive(unitsPerBox.value)) && (!keepQuantity.value || /^\d+(?:\.\d{1,4})?$/.test(keepQuantity.value))
  && (!props.line || !keepQuantity.value || canKeepQuantity(keepQuantity.value, props.line.remaining_purchase_quantity)))))
let requestNumber = 0

async function chooseMaterial(id: string, restore = false) {
  const request = ++requestNumber
  materialId.value = id
  catalog.value = undefined
  attributes.value = {}
  unitId.value = ''
  loading.value = true
  error.value = ''
  try {
    const item = await fetchPackagingMaterial(id)
    if (request !== requestNumber) return
    catalog.value = item
    if (restore && originalSelection) {
      attributes.value = Object.fromEntries(fields.value.filter(f => originalSelection.attributes[f.key]).map(f => [f.key, originalSelection.attributes[f.key]!]))
      unitId.value = choices.value?.units.find(unit => unit.id === originalSelection.unit_id)?.id || ''
    }
    if (!unitId.value && choices.value?.units.length === 1) unitId.value = choices.value.units[0]!.id
  } catch (cause) { if (request === requestNumber) error.value = materialCatalogError(cause) }
  finally { if (request === requestNumber) loading.value = false }
}

async function loadOptions() {
  if (isSkip) return
  loading.value = true
  error.value = ''
  try {
    const [materials, options] = await Promise.all([fetchPackagingMaterials(), fetchPackagingMaterialOptions()])
    summaries.value = materials
    definitions.value = options
    const initial = originalSelection?.catalog_id || source?.material_catalog_id
    if (initial && materials.some(m => m.id === initial)) await chooseMaterial(initial, true)
    if (props.kind) {
      const sameKind = materials.filter(m => ofKind(m.name))
      if (sameKind.length === 1) await chooseMaterial(sameKind[0]!.id)
    }
  } catch (cause) { error.value = materialCatalogError(cause) }
  finally { loading.value = false }
}
onMounted(loadOptions)

async function chooseAttribute(key: string, rawValue: string | undefined) {
  const value = rawValue?.trim()
  if (key === 'unit') {
    const unit = choices.value?.units.find(option => option.id === value || option.unit_name === value)
    if (unit || !value) { unitId.value = unit?.id || ''; return }
  }
  if (!value) { delete attributes.value[key]; return }
  // 只差写法的就是同一个，例如已有 19 又录 19mm
  const existing = availableValues(key).find(option => option === value) ?? availableValues(key).find(option => sameWriting(option, value, key))
  if (existing) { attributes.value[key] = existing; return }
  if (!catalog.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    catalog.value = await addPackagingMaterialOption(materialId.value, key, value, catalog.value.etag)
    if (key === 'unit') unitId.value = choices.value?.units.find(unit => unit.unit_name === value)?.id || ''
    else attributes.value[key] = availableValues(key).find(option => sameWriting(option, value, key)) ?? value
  } catch (cause) { error.value = materialCatalogError(cause) }
  finally { saving.value = false }
}
async function submit() {
  if (!ready.value || !selectedGroup.value || loading.value || saving.value) return
  const payload: PackagingRequirementInput = { operation: props.operation, group_id: selectedGroup.value.id }
  if (originalRows.length === 1) payload.line_id = originalRows[0]!.id
  else if (originalRows.length > 1) payload.line_ids = originalRows.map(row => row.id)
  if (!isSkip && catalog.value) {
    Object.assign(payload, { material_catalog_id: materialId.value, catalog_version: catalog.value.data.updated_at,
      attributes: attributes.value, unit_id: unitId.value })
    if (unitsPerBox.value) payload.units_per_box = unitsPerBox.value
    if (keepQuantity.value) payload.keep_quantity = keepQuantity.value
    if (!unitsPerBox.value || quantityEdited.value) {
      payload.required_quantity = quantity.value.trim()
    }
  }
  saving.value = true
  error.value = ''
  try {
    const page = await writePackagingRequirement(props.pageGroupIds, props.sessionId, props.etag, payload)
    const index = tasks.value.findIndex(([id]) => id === selectedTask.value)
    emit('saved', page)
    if (props.operation === 'add' && !props.taskId) {
      finishedTasks.value.add(selectedTask.value)
      await nextTick()
      const next = tasks.value[index] ?? tasks.value[0]
      if (next) {
        selectedTask.value = next[0]
        materialId.value = ''
        catalog.value = undefined
        attributes.value = {}
        unitId.value = ''
        unitsPerBox.value = ''
        quantityEdited.value = false
        quantity.value = ''
        return
      }
    }
    emit('close')
  } catch (cause) {
    const status = (cause as { response?: { status: number } })?.response?.status
    error.value = status === 412 ? '资料已变化，请返回采购页刷新后重试。' : materialCatalogError(cause)
  } finally { saving.value = false }
}
</script>

<template>
  <AppWindowDialog :model-value="true" :title="title"
    v-bind="operation === 'adjust' ? { width: 1070, height: 848, autoMaxHeightRatio: 1 } : { width: 720 }"
    :min-width="300" :minimizable="false"
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @update:model-value="v => { if (!v && !saving) emit('close') }">
    <div class="requirement-form">
      <label>生产任务单<ElSelect v-model="selectedTask" filterable aria-label="包材所属任务" :disabled="!!line || !!taskId || saving" placeholder="选择任务">
        <ElOption v-for="[id, number] in tasks" :key="id" :value="id" :label="number" />
      </ElSelect></label>
      <div v-if="bomSuggestion" class="reference wide"><strong>BOM 原建议 · {{ bomSuggestion.part_name_snapshot }}</strong>
        <span>{{ materialAttributeText(bomSuggestion).replace(/\n/g, '　') }}</span>
      </div>
      <div v-if="line && source" class="reference wide">
        <strong>{{ source.packaging_origin === 'MANUAL' ? '当前包材' : 'BOM 包材' }} · {{ source.part_name_snapshot || source.material_snapshot }}</strong>
        <span>{{ materialAttributeText(source).replace(/\n/g, '　') }}</span>
        <span>需求 {{ compactDecimal(line.required_quantity) }} {{ line.source_unit_text }}，剩余 {{ compactDecimal(line.remaining_purchase_quantity) }} {{ line.source_unit_text }}</span>
      </div>
      <p v-if="isSkip" class="wide">将本任务这项包材剩余的 {{ compactDecimal(line?.remaining_purchase_quantity) }} {{ line?.source_unit_text }} 标为无需采购。</p>
      <template v-else>
        <label class="wide">实际包材<ElSelect :model-value="materialId" aria-label="实际包材" filterable placeholder="选择包材品名"
          :loading="loading" :disabled="saving" @change="chooseMaterial($event)">
          <ElOption v-for="m in materialChoices" :key="m.id" :value="m.id" :label="m.name" />
        </ElSelect></label>
        <label v-for="field in fields" :key="field.key">{{ field.label }}
          <ElSelect :model-value="attributes[field.key]" :aria-label="field.label" filterable clearable allow-create default-first-option
            placeholder="选择，或输入新值后回车新增" :disabled="saving || loading" @change="chooseAttribute(field.key, $event)">
            <ElOption v-for="v in availableValues(field.key)" :key="v" :value="v" :label="v" />
          </ElSelect>
        </label>
        <span v-if="catalog && !haveSpec" class="quantity-hint wide">请选择实际{{ catalog.data.template_key === 'PACKAGING_GENERAL' ? '规格' : '尺寸' }}。</span>
        <label v-if="catalog">采购单位<ElSelect :model-value="unitId" aria-label="采购单位" filterable allow-create default-first-option :disabled="saving || loading" placeholder="选择，或输入新单位后回车新增" @change="chooseAttribute('unit', $event)">
          <ElOption v-for="u in choices?.units" :key="u.id" :label="u.unit_name" :value="u.id" />
        </ElSelect></label>
        <label v-if="line">原规格继续采购量<ElInput v-model="keepQuantity" aria-label="原规格继续采购量" inputmode="decimal"
          placeholder="0（全部换规格）" :disabled="saving" /></label>
        <label>{{ catalog?.data.template_key === 'CARTON' ? '每箱装成品数' : '每份包材装成品数' }}<ElInput v-model="unitsPerBox" aria-label="每份包材装成品数"
          inputmode="decimal" placeholder="可选，用于计算需求量" :disabled="saving" /></label>
        <label>{{ line ? '新规格需求量' : '需求量' }}<ElInput :model-value="quantity" aria-label="包材需求量" inputmode="decimal"
          :disabled="saving" placeholder="填写实际需求量" @update:model-value="(v: string) => { quantityEdited = !!v; quantity = v || suggestion }" /></label>
        <div v-if="suggestion" class="quantity-hint wide">本任务建议采购 {{ suggestion }} {{ choices?.units.find(u => u.id === unitId)?.unit_name }}</div>
        <div v-else-if="line && unitsPerBox" class="quantity-hint wide">请填写新规格的实际需求量。</div>
      </template>
      <p v-if="error" class="error wide" role="alert">{{ error }}</p>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="loading || !ready" @click="submit">{{ saveLabel }}</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.requirement-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 18px; }
.requirement-form label, .reference { display: grid; gap: 5px; }
.requirement-form .wide { grid-column: 1 / -1; }
.reference { background: var(--erp-color-surface-subtle); border-left: 2px solid var(--el-color-primary); padding: 8px 12px; }
.reference span, .quantity-hint { color: var(--el-text-color-secondary); }
.error { margin: 0; color: var(--el-color-danger); }
@media (max-width: 520px) { .requirement-form { grid-template-columns: 1fr; } }
</style>
