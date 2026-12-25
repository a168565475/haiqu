<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElButton, ElOption, ElSelect } from 'element-plus'
import { fetchMaterialCatalog, fetchMaterialCatalogs, materialCatalogError } from '@/api/materialCatalog'
import { fetchBomCatalogSelectionOptions } from '@/api/boms'
import { applyMaterialSelection } from '@/components/products/materialSelection'
import MaterialSelectionPanel from '@/components/products/MaterialSelectionPanel.vue'
import type { MaterialCatalog, MaterialCatalogSummary, MaterialSelectionInput } from '@/types/materialCatalog'
import type { BomLineInput } from '@/types/bom'

const props = defineProps<{ line: BomLineInput; refreshKey?: number; disabled?: boolean; lazy?: boolean; canAddCatalogName?: boolean; canEditCatalogAttributes?: boolean }>()
const emit = defineEmits<{ selected: [catalog: MaterialCatalog]; refreshed: [catalog: MaterialCatalog]; 'catalog-attribute-added': [id: string, previousVersion: string, version: string] }>()
const modelValue = computed(() => props.line.material_catalog_id || '')
const selectedName = computed(() => props.line.part_name)
const names = ref<MaterialCatalogSummary[]>([])
const namesLoaded = ref(false)
const loading = ref(false)
const selecting = ref(false)
const error = ref('')
const keyword = ref('')
let listRequest = 0
let selectionRequest = 0
let disposed = false

async function loadNames(query = '') {
  const token = ++listRequest
  keyword.value = query
  loading.value = true
  error.value = ''
  try {
    const rows: MaterialCatalogSummary[] = []
    let pages = 1
    for (let page = 1; page <= pages; page += 1) {
      const result = await fetchMaterialCatalogs({ category: 'FABRIC_SEMI', q: query, page, page_size: 100 })
      if (disposed || token !== listRequest) return
      rows.push(...result.data)
      pages = result.meta.total_pages
    }
    names.value = rows
    namesLoaded.value = true
  } catch (issue) {
    if (!disposed && token === listRequest) error.value = materialCatalogError(issue)
  } finally {
    if (!disposed && token === listRequest) loading.value = false
  }
}

async function readCatalog(id: string, refresh = false) {
  const token = ++selectionRequest
  const line = props.line
  const kind = line.component_kind
  selecting.value = true
  error.value = ''
  try {
    const result = await fetchMaterialCatalog(id)
    if (disposed || token !== selectionRequest || line !== props.line || kind !== line.component_kind) return
    if (result.data.category_key !== 'FABRIC_SEMI') throw new Error('请选择裁片品名。')
    const previous = line.material_selection ?? line.material_selection_snapshot
    const craftOptions = previous?.completed_craft ? null : await fetchBomCatalogSelectionOptions()
    if (disposed || token !== selectionRequest || line !== props.line) return
    const units = result.data.units.filter(item => item.scope === 'BASE' && item.selectable !== false)
    const unit = units.find(item => previous?.unit_id ? item.unit_id === previous.unit_id : item.unit_name === previous?.unit_name)
      || units.find(item => item.unit_name === '套')
    if (!unit) throw new Error('请先在当前裁片品名中配置单位。')
    let craft = previous?.completed_craft
    if (!craft) {
      const matches = craftOptions?.crafts.filter(item => item.craft_type === 'INTERNAL' && item.code === 'CUTTING') || []
      if (matches.length !== 1) throw new Error('请到“生产配置”里保留唯一一个启用的内部裁剪工艺后重试。')
      craft = { id: matches[0]!.id, craft_type: 'INTERNAL', code: matches[0]!.code }
    }
    const specification = line.specification
    const attributes = Object.fromEntries(Object.entries({
      material: line.material, width: line.fabric_width, color: line.cutting_color,
      specification: previous?.attributes.specification || specification,
    }).filter(([, value]) => value))
    const selection: MaterialSelectionInput = {
      catalog_version: result.data.updated_at, scope: 'BASE', processing_state: 'PROCESSED', semi_kind: 'CUTTING',
      attributes, completed_craft: { id: craft.id, craft_type: craft.craft_type, code: craft.code },
      unit_id: unit.unit_id,
    }
    applyMaterialSelection(line, result.data, selection)
    line.unit = unit.unit_name
    line.specification = specification
    if (refresh) emit('refreshed', result.data)
    else emit('selected', result.data)
  } catch (issue) {
    if (!disposed && token === selectionRequest && line === props.line) error.value = materialCatalogError(issue)
  } finally {
    if (!disposed && token === selectionRequest) selecting.value = false
  }
}

function choose(value: unknown) {
  if (typeof value === 'string') void readCatalog(value)
}

function visibleChange(visible: boolean) {
  if (visible && !namesLoaded.value && !loading.value) void loadNames()
}

async function reload() {
  const selectedId = modelValue.value
  const activeRequest = selectionRequest
  await loadNames(keyword.value)
  if (!disposed && !error.value && !props.line.material_catalog_archived && selectedId && modelValue.value === selectedId && selectionRequest === activeRequest) await readCatalog(selectedId, true)
}
watch(() => props.refreshKey, () => {
  if (!props.line.component_kind && (!props.lazy || namesLoaded.value || loading.value)) void reload()
})
watch(() => props.line.component_kind, () => { ++selectionRequest; selecting.value = false; error.value = '' })
onMounted(() => { if (!props.line.component_kind && !props.lazy) void loadNames() })
onBeforeUnmount(() => { disposed = true; ++listRequest; ++selectionRequest })
</script>

<template>
  <MaterialSelectionPanel v-if="line.component_kind" :key="`${line.id || line.client_key}-${line.component_kind}`" :line="line" section-title="裁剪明细" presentation="dropdown" component-reference :show-label="false" :refresh-key="refreshKey" :disabled="disabled" :lazy="lazy" :can-add-catalog-name="canAddCatalogName" :can-edit-catalog-attributes="canEditCatalogAttributes" @catalog-attribute-added="(id, previousVersion, version) => emit('catalog-attribute-added', id, previousVersion, version)" />
  <div v-else>
    <ElSelect :model-value="modelValue || ''" filterable remote :remote-method="loadNames"
      :loading="loading || selecting" :disabled="disabled || selecting || !!error" :placeholder="line.component_kind && !modelValue && selectedName ? selectedName : '选择已有品名'"
      :aria-label="line.component_kind ? '品名' : '裁片品名'" no-data-text="暂无品名，请到“原料管理”新增" @change="choose" @visible-change="visibleChange">
      <ElOption v-if="modelValue && !names.some(item => item.id === modelValue)" :value="modelValue" :label="selectedName" :disabled="!lazy || namesLoaded" />
      <ElOption v-for="item in names" :key="item.id" :value="item.id" :label="item.name" />
    </ElSelect>
    <small v-if="error" role="alert">{{ error }} <ElButton link size="small" @click="reload">重试</ElButton></small>
  </div>
</template>
