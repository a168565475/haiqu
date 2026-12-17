<script setup lang="ts">
import { computed, nextTick, ref, useId, watchPostEffect } from 'vue'
import { Button as VanButton, Field as VanField, Icon as VanIcon } from 'vant'
import type { FieldInstance } from 'vant'
import type { MaterialIssueSourceKind, MaterialRequirement } from '@/types/materialIssue'
import {
  isRawIssuePipe, issueLineQuantityText, issueQuantityUnit, issueSetUsage, materialAttributes,
  materialCardIdentity, omittedQuantity, pipePlan,
} from '@/utils/materialQuantities'

const props = defineProps<{
  row: MaterialRequirement; quantity: string; error: string; disabled: boolean
  direct: boolean; pipeInRoots: boolean; usesSets: boolean; skipped: boolean; taskWithSemi?: boolean
  referenceColorId?: string
  taskAssembly?: boolean
}>()
const emit = defineEmits<{
  'update:quantity': [value: string]; source: [value: MaterialIssueSourceKind]; skip: []; undo: []
}>()
const undoButton = ref<HTMLButtonElement>()
const quantityField = ref<FieldInstance>()
const edited = ref(false)
const visibleError = computed(() => props.usesSets && omittedQuantity(props.quantity) && (props.quantity !== '' || edited.value)
  ? '请填大于 0 的数量' : props.error)
const errorId = useId()
// Vant 把外部 aria 属性挂到外层单元格，读屏提示要关联到实际编辑的输入框。
watchPostEffect(() => {
  const input = quantityField.value?.$el.querySelector('input')
  if (!input) return
  input.setAttribute('aria-invalid', String(Boolean(visibleError.value)))
  if (visibleError.value) input.setAttribute('aria-describedby', errorId)
  else input.removeAttribute('aria-describedby')
})
const manualQuantityHint = computed(() => {
  if (!props.usesSets || props.row.section_code === 'PACKAGING' || issueSetUsage(props.row, props.referenceColorId) != null) return ''
  if (props.taskAssembly) {
    const options = props.row.product_color_options
    if (options?.length === 1 && options[0]?.quantity_per_set) return '仅' + options[0].label + '款使用，请按实领数量填写。'
    if (options?.some(option => option.quantity_per_set)) return '各款用量不一致，请按实领数量填写。'
    return '没有统一的单套用量，请按实领数量填写。'
  }
  return props.taskWithSemi ? '这项请按实际领取数量填写。' : '缺少 BOM 单位用量，请手填本次申请数量。'
})
const identity = computed(() => materialCardIdentity(props.row))
const unit = computed(() => issueQuantityUnit(props.row, props.pipeInRoots))
const isPipe = computed(() => isRawIssuePipe(props.row))
const canChooseDirect = computed(() => props.row.component_kind === 'CUT_PIECE' && props.row.direct_available_quantity != null)
const pipeHint = computed(() => !props.pipeInRoots && isPipe.value && !omittedQuantity(props.quantity) ? pipePlan(props.quantity, props.row) : null)
const lineQuantity = (value: string | null | undefined) => issueLineQuantityText(value, props.row, props.pipeInRoots, true)
function formatQuantity(value: string) {
  // 整次拒绝非法输入，避免把粘贴的负数或科学计数法变成另一个数量。
  return /^\d*(?:\.\d*)?$/.test(value) ? value.replace(/^\./, '0.') : props.quantity
}
async function skip() {
  emit('skip')
  await nextTick()
  undoButton.value?.focus()
}
async function undo() {
  emit('undo')
  await nextTick()
  quantityField.value?.focus()
}
</script>

<template>
  <article class="section-card issue-material" :class="skipped ? 'skipped-card' : 'material-card'" :aria-label="row.material_name">
    <div v-if="skipped" class="skipped-row"><span role="status">本次已跳过{{ row.material_name }}</span>
      <button ref="undoButton" type="button" class="text-action" :disabled="disabled" @click="undo">撤销</button>
    </div>
    <template v-else>
      <h2>{{ row.material_name }}<span v-if="identity.specification">{{ identity.specification }}</span></h2>
      <p v-if="identity.description" class="spec-description">{{ identity.description }}</p>
      <div v-if="canChooseDirect || direct" class="material-source" role="group" :aria-label="`${row.material_name}领取来源`">
        <span>领取来源</span>
        <VanButton size="small" :type="!direct ? 'primary' : 'default'" :aria-pressed="!direct" :disabled="disabled" @click="emit('source', 'STOCK')">库存领取</VanButton>
        <VanButton size="small" :type="direct ? 'primary' : 'default'" :aria-pressed="direct" :disabled="disabled || !canChooseDirect" @click="emit('source', 'CUTTING_DIRECT')">裁剪直交</VanButton>
      </div>
      <div class="available"><span>{{ direct ? '现在可直交' : '现在能领' }}</span><strong>{{ lineQuantity(direct ? row.direct_available_quantity : row.max_issue_quantity) }}</strong></div>
      <VanField ref="quantityField" class="request-field" :class="{ 'request-field--invalid': !!visibleError }" label="这次要领" :title="visibleError || undefined"
        :aria-label="`${row.material_name}这次要领的数量，单位${unit}`" :model-value="quantity" type="text" enterkeyhint="next" :inputmode="pipeInRoots && isPipe ? 'numeric' : 'decimal'"
        placeholder="输入数量" :formatter="formatQuantity" :disabled="disabled" :error-message="visibleError" @update:model-value="edited = true; emit('update:quantity', $event)">
        <template #button><span class="request-unit">{{ unit }}</span></template>
        <template #error-message="{ message }"><span :id="errorId" role="alert">{{ message }}</span><button v-if="!disabled" type="button" class="text-action" @click="skip">这项先不领</button></template>
      </VanField>
      <p v-if="manualQuantityHint" class="notice">{{ manualQuantityHint }}</p>
      <p v-if="pipeHint && !pipeHint.error" class="notice pipe-hint">本次折合 {{ pipeHint.bars }} 根／{{ pipeHint.meters }} 米。</p>
      <p v-for="message in row.validation_errors" :key="message" class="configuration-error">{{ message }}</p>
      <details class="material-details">
        <summary><span class="closed-label">查看详情</span><span class="open-label">收起详情</span><VanIcon name="arrow-down" aria-hidden="true" /></summary>
        <dl>
          <div><dt>总共需要</dt><dd>{{ lineQuantity(row.required_quantity) }}</dd></div>
          <div><dt>已经领了</dt><dd>{{ lineQuantity(row.internal_issued_quantity) }}</dd></div>
          <div><dt>待审核</dt><dd>{{ lineQuantity(row.pending_issue_quantity) }}</dd></div>
          <div><dt>类别</dt><dd class="material-kind" :class="{ 'material-kind--semi': row.line_type === 'SEMI' }">{{ row.component_kind === 'CUT_PIECE' ? '裁片' : row.component_kind === 'SEWN_PART' ? '车缝部位' : row.line_type === 'SEMI' ? '半成品' : row.section_code === 'PACKAGING' ? '包材' : '原材料' }}</dd></div>
          <div v-if="row.material_number"><dt>物料编号</dt><dd>{{ row.material_number }}</dd></div>
          <div v-if="row.specification && row.specification !== identity.specification"><dt>原规格</dt><dd>{{ row.specification }}</dd></div>
          <div v-if="row.completed_craft"><dt>已完成工艺</dt><dd>{{ row.completed_craft }}</dd></div>
          <div v-if="row.parent_part_name"><dt>所属部位</dt><dd>{{ row.parent_part_name }}</dd></div>
        </dl>
        <p v-if="row.part_names?.length || row.conversion_snapshot?.part_name">部位：{{ row.part_names?.join('、') || row.conversion_snapshot?.part_name }}</p>
        <p v-if="isPipe"><template v-if="!pipeInRoots">每根切 {{ row.conversion_snapshot?.pieces_per_bar || '—' }} 支，</template>原长 {{ row.conversion_snapshot?.raw_bar_length_m || '—' }} 米。</p>
        <p v-for="field in materialAttributes(row)" :key="field.key">{{ field.label }}：{{ field.value }}</p>
        <p v-if="direct">由裁剪车间直接交给车缝，仓库库存不扣减。</p>
        <template v-else><p>库存可用 {{ lineQuantity(row.available_stock) }} · 已外发 {{ lineQuantity(row.outsourcing_issued_quantity) }}</p>
          <p v-if="row.warehouse_zones?.length">库区：{{ row.warehouse_zones.join('、') }}</p></template>
      </details>
    </template>
  </article>
</template>

<style scoped>
.issue-material { --ink: #18232d; --secondary: #4f5d68; --line: #d2d9df; --danger: #ab302a; --action: #174e83; padding: 17px 18px 0; border: 1px solid var(--line); color: var(--ink); font-size: 18px; line-height: 1.45; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
h2 { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 12px; margin: 0; font-size: 26px; line-height: 1.45; }
h2 span { min-width: 0; font-size: 21px; font-weight: 600; }
p { margin: 0; }
.spec-description { margin-top: 2px; color: var(--secondary); }
.material-source { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 12px; }
.material-source .van-button { min-height: 44px; font-size: 16px; }
.available, .skipped-row, .material-details summary, .material-details dl div { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.available { margin-top: 15px; min-height: 40px; }
.available strong { text-align: right; font-size: 20px; font-weight: 600; }
.request-field { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: 0 10px; margin-top: 6px; padding: 0; color: inherit; font-size: inherit; line-height: inherit; background: transparent; overflow: visible; }
.request-field::after { display: none; }
.request-field :deep(.van-field__label) { width: auto; margin: 0; color: inherit; }
.request-field :deep(.van-field__value) { display: contents; }
.request-field :deep(.van-field__body) { justify-self: end; min-width: 0; width: min(100%, 162px); min-height: 54px; padding: 0 12px; border: 1.5px solid var(--secondary); border-radius: 8px; }
.request-field--invalid :deep(.van-field__body) { border: 2px solid var(--danger); }
.request-field :deep(.van-field__body:focus-within) { outline: 2px solid var(--action); outline-offset: 2px; }
.request-field :deep(.van-field__control) { height: 50px; min-width: 0; color: var(--ink); outline: 0; font-size: 27px; font-weight: 650; text-align: right; }
.request-field :deep(.van-field__control::placeholder) { font-size: 18px; font-weight: 400; color: var(--secondary); }
.request-field :deep(.van-field__button) { padding-left: 6px; }
.request-unit { color: var(--ink); white-space: nowrap; }
.request-field :deep(.van-field__error-message) { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 2px 10px; grid-column: 1 / -1; margin-top: 5px; color: var(--danger); font-size: 18px; line-height: 1.45; font-weight: 600; }
.text-action { min-height: 46px; padding: 4px 0 4px 6px; border: 0; background: transparent; font: inherit; font-weight: 400; color: var(--action); text-decoration: underline; text-underline-offset: 4px; cursor: pointer; }
.notice, .configuration-error { margin-top: 6px; font-size: 16px; color: var(--secondary); }
.configuration-error { color: var(--danger); }
.skipped-row { padding-bottom: 16px; }
.material-details { margin-top: 12px; border-top: 1px solid var(--line); }
.material-details summary { min-height: 46px; padding: 5px 0; color: var(--secondary); cursor: pointer; list-style: none; }
summary::-webkit-details-marker, .open-label, details[open] .closed-label { display: none; }
details[open] .open-label { display: inline; }
details[open] .van-icon { transform: rotate(180deg); }
.material-details dl { margin: 0; padding-bottom: 10px; }
.material-details dl div { align-items: baseline; padding: 4px 0; }
.material-details dt { flex-shrink: 0; }
.material-details dd { margin: 0; text-align: right; }
.material-details p { margin-bottom: 8px; color: var(--secondary); }
</style>
