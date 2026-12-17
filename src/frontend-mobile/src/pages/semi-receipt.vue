<script setup lang="ts">
import { focusNextQuantity } from '@/utils/quantityInputFocus'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ActionSheet as VanActionSheet, Button as VanButton, DatePicker as VanDatePicker, Field as VanField, Icon as VanIcon, Loading as VanLoading, Popup as VanPopup, showDialog } from 'vant'
import 'vant/es/action-sheet/style'
import type { PickerConfirmEventParams, PickerOption } from 'vant'
import 'vant/es/button/style'
import 'vant/es/date-picker/style'
import 'vant/es/field/style'
import 'vant/es/icon/style'
import 'vant/es/loading/style'
import 'vant/es/popup/style'
import WorkPage from '@/components/WorkPage.vue'
import { useAuthStore } from '@/stores/auth'
import { createSemiReceipt, fetchSemiReceiptPreview, findSemiReceipt } from '@/api/semiReceipts'
import { fetchMobilePlans } from '@/api/mobilePlans'
import type { MobilePlan } from '@/types/mobilePlan'
import { displayProductColor, semiReceiptTitle } from '@/utils/planDisplay'
import type { PendingSemiReceipt, SemiReceiptLine, SemiReceiptPreview, SemiReceiptResult } from '@/types/semiReceipts'
import { errorMessage } from '@/utils/errors'
import { createRequestId } from '@/utils/requestId'
import { quantityText, shanghaiToday, validProductionDate } from '@/utils/reporting'
import { formatSemiQuantity, parsePendingSemiReceipt, semiAttributeLabels, semiLineError, semiLineName, semiPageBlockers, semiPreviewWhole, semiReceiptFailure, semiReceiptLines, semiReceiptScope, semiReceiptTotal, semiReceiptUuid, semiWhole } from '@/utils/semiReceipts'
import { createSemiReceiptPending } from '@/utils/semiReceiptPending'
import { validSetCount } from '@/utils/materialQuantities'

const route = useRoute(), router = useRouter(), auth = useAuthStore()
const owner = { userId: auth.user?.id ?? null, generation: auth.generation }
let alive = true, sequence = 0, controller: AbortController | null = null
let store: ReturnType<typeof createSemiReceiptPending> | null = null, pendingRaw: string | null = null
const title = computed(() => semiReceiptTitle(route.query.plan_category))
const colorTask = computed(() => {
  const { production_task_id, plan_category, schedule_product_id } = route.query
  if (schedule_product_id !== undefined || typeof production_task_id !== 'string' || !semiReceiptUuid.test(production_task_id)
    || (plan_category !== 'CUTTING' && plan_category !== 'SEWING')) return null
  return { production_task_id, plan_category }
})
const choices = ref<MobilePlan[]>([])
const receiptPage = ref<HTMLElement>()
const productNames = computed(() => [...new Set(choices.value.map(row => row.product.name))].join('、'))
const selectedId = ref('')
const showColors = ref(false)
const colorOptions = computed(() => choices.value.map((plan, index) => {
  const { color, name, material, specification, quantity, unit } = plan.product
  const repeated = choices.value.some(other => other !== plan && other.product.color === color)
  const draft = plan.schedule_product_id === selectedId.value ? currentDraft.value : drafts.value[plan.schedule_product_id]
  const state = draft?.invalid ? '待修改' : draft?.filled ? '已填写' : '未填写'
  return {
    id: plan.schedule_product_id, name: `${displayProductColor(color) || '未填颜色'} · ${quantityText(quantity)} ${unit}`,
    subname: [name, repeated && material, repeated && specification, repeated && `第${index + 1}项`, state].filter(Boolean).join(' · '),
  }
}))
const selectedColor = computed(() => colorOptions.value.find(option => option.id === selectedId.value))
// 每款保留自己的排产来源、裁片和额度版本，只合并本次填写的申请。
const scope = computed(() => semiReceiptScope(colorTask.value
  ? { schedule_product_id: selectedId.value, plan_category: colorTask.value.plan_category } : route.query))
const canView = computed(() => auth.hasPermission('inventory.view_internalsemifinishedreceipt'))
const canCreate = computed(() => canView.value && auth.hasPermission('inventory.add_internalsemifinishedreceipt'))
const preview = ref<SemiReceiptPreview | null>(null), pending = ref<PendingSemiReceipt | null>(null), result = ref<SemiReceiptResult | null>(null)
const quantities = ref<Record<string, string>>({}), receiptDate = ref(''), remark = ref('')
const loading = ref(false), saving = ref(false), storageBlocked = ref(false), needsRefresh = ref(false)
const loadError = ref(''), actionError = ref('')
const sourceUnavailable = ref(false)
const showDate = ref(false), pickerDate = ref<string[]>([])
const current = () => alive && auth.user?.id === owner.userId && auth.generation === owner.generation
const colorLocked = computed(() => !current() || loading.value || saving.value || !!pending.value || choices.value.length < 2)
const blockers = computed(() => preview.value ? semiPageBlockers(preview.value) : [])
const locked = computed(() => loading.value || saving.value || Boolean(pending.value) || storageBlocked.value || needsRefresh.value || !current() || !canCreate.value || Boolean(blockers.value.length))
const available = (line: SemiReceiptLine) => (semiPreviewWhole(line.can_receive) ?? 0n) > 0n && (scope.value?.plan_category !== 'METAL' || line.metal_processing?.basis_ready)
const pieceIds = ref(new Set<string>())
const pieceDraft = ref(new Set<string>())
const showPieces = ref(false)
const pieces = computed(() => preview.value?.plan_category === 'CUTTING' ? preview.value.lines.filter(available) : [])
const pieceGroups = computed(() => {
  const groups = new Map<string, SemiReceiptLine[]>()
  for (const piece of pieces.value) {
    const parent = piece.parent_part_name || '裁片'
    const group = groups.get(parent) || []
    group.push(piece)
    groups.set(parent, group)
  }
  return groups
})
const entryLines = computed(() => {
  const lines = preview.value?.lines ?? []
  if (preview.value?.plan_category !== 'CUTTING') return lines
  if (pending.value) {
    const submitted = new Set(pending.value.payload.lines.map(line => line.bom_line_id))
    return lines.filter(line => submitted.has(line.bom_line_id))
  }
  if (!pieces.value.length) return lines
  if (pieces.value.length === 1) return pieces.value
  return pieces.value.filter(line => pieceIds.value.has(line.bom_line_id))
})
const setCount = ref('')
const setError = computed(() => setCount.value && !validSetCount(setCount.value) ? '请输入 1 至 2147483647 的整数' : '')
const fillable = computed(() => {
  if (preview.value?.production_task_id && !preview.value.product_unit) return []
  return entryLines.value.filter(line => available(line) && (semiPreviewWhole(line.usage) ?? 0n) > 0n)
})
function changeSets(value: string) {
  const previous = setError.value ? '' : setCount.value
  setCount.value = value.trim()
  if (previous === setCount.value) return
  for (const line of fillable.value) {
    const id = line.bom_line_id, usage = semiPreviewWhole(line.usage)!
    if (setCount.value && !setError.value) quantities.value[id] = String(usage * BigInt(setCount.value))
    else if (previous && quantities.value[id] === String(usage * BigInt(previous))) quantities.value[id] = ''
  }
}
const selectedLines = computed(() => entryLines.value.filter(line => (semiWhole(quantities.value[line.bom_line_id] || '') ?? 0n) > 0n))
const total = computed(() => semiReceiptTotal(selectedLines.value, quantities.value))
interface ColorDraft {
  preview: SemiReceiptPreview
  entries: SemiReceiptLine[]
  quantities: Record<string, string>
  pieces: Set<string>
  sets: string
  remark: string
  filled: boolean
  invalid: boolean
  refresh: boolean
}
const drafts = ref<Record<string, ColorDraft>>({})
const currentDraft = computed<ColorDraft | undefined>(() => {
  if (!colorTask.value || !preview.value || !selectedId.value) return
  const invalid = needsRefresh.value || !!setError.value ||
    entryLines.value.some(line => semiLineError(preview.value!, line, quantities.value[line.bom_line_id] || ''))
  return { preview: preview.value, entries: entryLines.value, quantities: quantities.value,
    pieces: pieceIds.value, sets: setCount.value, remark: remark.value, filled: !!selectedLines.value.length,
    invalid, refresh: needsRefresh.value }
})
const otherDrafts = computed(() => Object.entries(drafts.value).filter(([id]) => id !== selectedId.value))
const invalidOther = computed(() => otherDrafts.value.find(([, draft]) => draft.invalid)?.[0])
const filledDrafts = computed(() => {
  const rows = otherDrafts.value.map(([, draft]) => draft)
  if (currentDraft.value) rows.unshift(currentDraft.value)
  return rows.filter(draft => draft.filled)
})
const footerText = computed(() => {
  if (pending.value) return '原编号核对结果，勿重复申请'
  if (invalidOther.value) return `${colorOptions.value.find(item => item.id === invalidOther.value)?.name} 待修改`
  if (choices.value.length > 1) return `已填 ${filledDrafts.value.length} / ${choices.value.length} 款色${total.value ? ' · 当前 ' + total.value : ''}`
  return `本次 ${selectedLines.value.length} 项${total.value ? ' · ' + total.value : ''}`
})
const hasAvailable = computed(() => preview.value?.lines.some(available) ?? false)
const canSubmit = computed(() => current() && !storageBlocked.value && !saving.value && !loading.value && !result.value && !showPieces.value
  && (pending.value ? canView.value && !pending.value.conflict : canCreate.value && preview.value && !needsRefresh.value && !blockers.value.length && !setError.value
    && !invalidOther.value && ((hasAvailable.value && entryLines.value.length > 0) || filledDrafts.value.length > 0)
    && !entryLines.value.some(line => semiLineError(preview.value!, line, quantities.value[line.bom_line_id] || ''))))
const minDate = computed(() => new Date(Math.min(Number(shanghaiToday().slice(0, 4)) - 10, Number(receiptDate.value.slice(0, 4)) || 9999), 0, 1))
const maxDate = computed(() => new Date(Math.max(Number(shanghaiToday().slice(0, 4)) + 10, Number(receiptDate.value.slice(0, 4)) || 0), 11, 31))
const conflictMessage = '原请求编号存在内容冲突，已保留原请求，请联系管理员在 ERP 核对入库记录，勿重新申请。'
watch(locked, value => { if (value) showDate.value = false })

function openDate() { if (!locked.value) { pickerDate.value = receiptDate.value.split('-'); showDate.value = true } }
function confirmDate({ selectedValues }: PickerConfirmEventParams) {
  if (locked.value) return
  const value = selectedValues.join('-')
  if (validProductionDate(value)) { receiptDate.value = value; showDate.value = false }
}
function formatDate(type: string, option: PickerOption) { return { ...option, text: `${option.text}${({ year: '年', month: '月', day: '日' } as Record<string, string>)[type] || ''}` } }
function openPieces() {
  if (locked.value || pieces.value.length < 2) return
  pieceDraft.value = new Set(pieceIds.value)
  showPieces.value = true
}
async function focusEntry() {
  await nextTick()
  const root = receiptPage.value
  if (!root?.isConnected || locked.value || showColors.value || showPieces.value) return
  const inputs = Array.from(root.querySelectorAll<HTMLInputElement>('.semi-quantity input:enabled'))
  const sets = root.querySelector<HTMLInputElement>('.semi-sets input:enabled')
  const next = sets && !setCount.value && !inputs.some(input => input.value)
    ? sets : inputs.find(input => !input.value) || inputs[0]
  next?.focus()
  next?.select()
}
function applyPieces() {
  if (locked.value) return
  const previous = pieceIds.value
  pieceIds.value = pieceDraft.value
  for (const id of Object.keys(quantities.value)) {
    if (!pieceIds.value.has(id)) delete quantities.value[id]
  }
  if (!fillable.value.length) setCount.value = ''
  if (setCount.value && !setError.value) {
    for (const line of fillable.value) {
      if (!previous.has(line.bom_line_id)) quantities.value[line.bom_line_id] = String(semiPreviewWhole(line.usage)! * BigInt(setCount.value))
    }
  }
  showPieces.value = false
  void focusEntry()
}
async function load(onEntry = false) {
  if (!scope.value || !current() || storageBlocked.value || saving.value || !canView.value) return
  controller?.abort(); controller = new AbortController()
  const request = ++sequence, source = scope.value
  loading.value = true; loadError.value = ''; sourceUnavailable.value = false; preview.value = null
  try {
    const data = await fetchSemiReceiptPreview(source, controller.signal)
    if (!current() || request !== sequence) return
    preview.value = data; setCount.value = ''; needsRefresh.value = false; receiptDate.value ||= data.receipt_date
    if (!pending.value) {
      quantities.value = Object.fromEntries(data.lines.map(line => [line.bom_line_id, quantities.value[line.bom_line_id] || '']))
      if (data.plan_category === 'CUTTING') pieceIds.value = new Set(pieces.value.map(line => line.bom_line_id).filter(id => pieceIds.value.has(id)))
    }
  }
  catch (error) {
    if (current() && request === sequence) {
      sourceUnavailable.value = (error as { response?: { status?: number } })?.response?.status === 404
      loadError.value = sourceUnavailable.value
        ? pending.value
          ? '当前生产计划不存在或暂不可访问。原提交已保留，请使用“核对本次提交”确认结果。'
          : '未找到可访问的生产计划，请返回生产入库重新选择。'
        : errorMessage(error, `${title.value}信息加载失败，请重试。`)
    }
  }
  finally { if (current() && request === sequence) loading.value = false }
  if (onEntry && request === sequence && preview.value && !locked.value) {
    if (pieces.value.length > 1) openPieces()
    else await focusEntry()
  }
}
function pendingStore(id: string, category: SemiReceiptPreview['plan_category']) {
  return createSemiReceiptPending(id, category, owner, () => ({ userId: alive ? auth.user?.id ?? null : null, generation: auth.generation }))
}
async function loadColors() {
  const task = colorTask.value
  if (!task || !current() || !canView.value || saving.value || pending.value) return
  controller?.abort()
  controller = new AbortController()
  const request = ++sequence
  loading.value = true
  loadError.value = ''
  try {
    const response = await fetchMobilePlans({ ...task, page_by: 'task' }, controller.signal)
    if (!current() || request !== sequence) return
    const rows = new Map<string, MobilePlan>()
    const unresolved = new Set<string>()
    for (const plan of response.data) {
      const id = plan.schedule_product_id
      if (plan.production_task_id !== task.production_task_id || plan.plan_category !== task.plan_category || !semiReceiptUuid.test(id)) continue
      if (pendingStore(id, plan.plan_category === 'CUTTING' ? 'CUTTING' : 'SEWING').read() !== null) unresolved.add(id)
      if (plan.can_receive_semi || unresolved.has(id)) rows.set(id, plan)
    }
    choices.value = [...rows.values()]
    if (!rows.size) { loadError.value = '没有可入库的款色，请返回生产入库核对。'; return }
    const id = unresolved.size === 1 ? [...unresolved][0] : rows.size === 1 ? choices.value[0]?.schedule_product_id : undefined
    if (id) { selectedId.value = id; initialize() }
    else showColors.value = true
  }
  catch (error) {
    if (current() && request === sequence) loadError.value = errorMessage(error, '读取入库颜色失败，请重试。')
  }
  finally { if (current() && request === sequence) loading.value = false }
}
function selectColor(option: { id: string }) {
  showColors.value = false
  if (colorLocked.value || selectedId.value === option.id || !choices.value.some(plan => plan.schedule_product_id === option.id)) return
  if (currentDraft.value) drafts.value[selectedId.value] = currentDraft.value
  selectedId.value = option.id
  initialize()
}
function initialize() {
  controller?.abort(); sequence++; store = null
  showPieces.value = false; pieceIds.value = new Set(); setCount.value = ''
  loading.value = false; saving.value = false; showDate.value = false
  pending.value = null; pendingRaw = null; result.value = null; storageBlocked.value = false; needsRefresh.value = false
  loadError.value = ''; actionError.value = ''; sourceUnavailable.value = false; preview.value = null; quantities.value = {}; remark.value = ''
  if (colorTask.value && !selectedId.value) {
    if (canView.value) void loadColors()
    else loadError.value = `当前账号没有${title.value}查看和申请权限。`
    return
  }
  if (!scope.value) { loadError.value = `入库来源参数无效，请从金工、裁剪或车缝计划重新进入${title.value}。`; return }
  const sourceKey = scope.value.schedule_product_id ?? `task:${scope.value.production_task_id}`
  store = pendingStore(sourceKey, scope.value.plan_category)
  try {
    pendingRaw = store.read()
    if (pendingRaw !== null) {
      pending.value = parsePendingSemiReceipt(pendingRaw, scope.value)
      const payload = pending.value.payload
      quantities.value = Object.fromEntries(payload.lines.map(line => [line.bom_line_id, String(line.quantity)]))
      receiptDate.value = payload.receipt_date; remark.value = payload.remark
      if (pending.value.conflict) actionError.value = conflictMessage
    }
  }
  catch (error) { storageBlocked.value = true; loadError.value = errorMessage(error, '无法读取原提交记录，已保留并暂停提交。'); return }
  if (!canView.value || !pending.value && !canCreate.value) { loadError.value = `当前账号没有${title.value}查看和申请权限。`; return }
  const draft = drafts.value[selectedId.value]
  if (draft && !pending.value) {
    preview.value = draft.preview
    quantities.value = { ...draft.quantities }
    pieceIds.value = new Set(draft.pieces)
    setCount.value = draft.sets
    remark.value = draft.remark
    needsRefresh.value = draft.refresh
    if (pieces.value.length > 1 && !pieceIds.value.size) openPieces()
    else void focusEntry()
    return
  }
  void load(true)
}
function finish(saved: SemiReceiptResult, activeStore: NonNullable<typeof store>, raw: string) {
  result.value = saved
  try { activeStore.consume(raw); pending.value = null; pendingRaw = null }
  catch { storageBlocked.value = true; actionError.value = '申请已提交，但原请求记录未能清理；请保留单号并联系管理员核对，勿重复申请。' }
}
function verifyPending(activeStore: NonNullable<typeof store>, raw: string) {
  try { activeStore.assertUnchanged(raw) }
  catch (error) { storageBlocked.value = true; throw error }
}
async function postPending(activeStore: NonNullable<typeof store>, request: number, recovering: boolean) {
  const original = pending.value!, raw = pendingRaw!
  verifyPending(activeStore, raw)
  try {
    const saved = await createSemiReceipt(original.payload, original.etag)
    if (!current() || request !== sequence) return
    finish(saved, activeStore, raw)
  }
  catch (error) {
    if (!current() || request !== sequence) return
    const kind = semiReceiptFailure(error, recovering)
    if (kind === 'conflict') {
      const conflict = { ...original, conflict: true }, nextRaw = JSON.stringify(conflict)
      try { activeStore.replace(raw, nextRaw); pending.value = conflict; pendingRaw = nextRaw; actionError.value = conflictMessage }
      catch { storageBlocked.value = true; actionError.value = '冲突记录无法保存，已保留原记录并暂停提交，请联系管理员核对。' }
    }
    else if (kind === 'deleted' || kind === 'rejected') {
      try {
        activeStore.consume(raw); pending.value = null; pendingRaw = null
        // 多色时变化的可能是其他款，保留各色填写，按提示切换到对应款刷新。
        needsRefresh.value = !original.payload.other_products?.length
      }
      catch { storageBlocked.value = true; actionError.value = '待核对记录无法更新，已保留并暂停提交，请联系管理员核对。'; return }
      actionError.value = `${errorMessage(error)} 请刷新入库额度后重新核对。`
    }
    else actionError.value = `${errorMessage(error)} 本次提交结果尚未确认，请使用原编号“核对本次提交”，勿另建单据。`
  }
}
async function recoverPending(activeStore: NonNullable<typeof store>, request: number) {
  const original = pending.value!, raw = pendingRaw!
  verifyPending(activeStore, raw)
  if (original.payload.other_products?.length && canCreate.value) {
    await postPending(activeStore, request, true)
    return
  }
  try {
    const saved = await findSemiReceipt(original.payload.request_id)
    if (current() && request === sequence) finish(saved, activeStore, raw)
  }
  catch (error) {
    if (!current() || request !== sequence) return
    if ((error as { response?: { status?: number } })?.response?.status === 404) {
      if (!canCreate.value) { actionError.value = '尚未查到原单，当前账号没有申请权限；原请求已保留，请联系管理员核对。'; return }
      await postPending(activeStore, request, true)
    }
    else actionError.value = `${errorMessage(error)} 原提交已保留，请稍后继续核对。`
  }
}
async function submit() {
  if (!canSubmit.value || !store || !scope.value) return
  saving.value = true; actionError.value = ''
  const request = sequence
  let activeStore = store
  try {
    await auth.refresh(true)
    if (!current() || request !== sequence) return
    if (!canView.value || !pending.value && !canCreate.value) { actionError.value = `当前账号没有${title.value}查看和申请权限。`; return }
    if (pending.value) {
      if (pending.value.conflict) { actionError.value = conflictMessage; return }
      await recoverPending(activeStore, request)
      return
    }
    if (!preview.value || needsRefresh.value) return
    if (!validProductionDate(receiptDate.value)) { actionError.value = '请选择有效收货日期。'; return }
    const [first, ...others] = filledDrafts.value.map(draft => ({
      schedule_product_id: draft.preview.schedule_product_id!, etag: draft.preview.etag, remark: draft.remark.trim(),
      lines: semiReceiptLines({ ...draft.preview, lines: draft.entries }, draft.quantities),
    }))
    const source = first ? { schedule_product_id: first.schedule_product_id, plan_category: scope.value.plan_category } : scope.value
    const original: PendingSemiReceipt = { etag: first?.etag ?? preview.value.etag, payload: {
      request_id: createRequestId(), ...source,
      receipt_date: receiptDate.value, remark: first?.remark ?? remark.value.trim(),
      lines: first?.lines ?? semiReceiptLines({ ...preview.value, lines: entryLines.value }, quantities.value),
      ...(others.length ? { other_products: others } : {}),
    } }
    try {
      if (first) {
        for (const row of others) {
          if (pendingStore(row.schedule_product_id, source.plan_category).read() !== null) throw new Error('已有待核对记录，请重新打开本页核对。')
        }
        activeStore = pendingStore(first.schedule_product_id, source.plan_category)
        store = activeStore
      }
      const raw = JSON.stringify(original)
      activeStore.write(raw); pending.value = original; pendingRaw = raw
    }
    catch (error) { storageBlocked.value = true; actionError.value = errorMessage(error, '无法保存提交编号，已暂停提交，请重新打开本页核对。'); return }
    await postPending(activeStore, request, false)
  }
  catch (error) {
    if (current() && request === sequence) {
      actionError.value = errorMessage(error, '提交核验失败，请重试。')
    }
  }
  finally { if (current() && request === sequence) saving.value = false }
}
async function allowLeave(to: { path: string }) {
  if (['/login', '/auth/waiting-role'].includes(to.path) || result.value || !saving.value && !pending.value) return true
  await showDialog({ title: '请先核对本次提交', message: '入库提交结果尚未确认，请留在当前页面核对原请求，避免重复申请。' })
  return false
}
function beforeUnload(event: BeforeUnloadEvent) { if (!result.value && (saving.value || pending.value)) { event.preventDefault(); event.returnValue = '' } }
onBeforeRouteLeave(allowLeave); onBeforeRouteUpdate(allowLeave)
window.addEventListener('beforeunload', beforeUnload)
watch(() => route.query, () => {
  selectedId.value = ''
  drafts.value = {}
  receiptDate.value = ''
  choices.value = []
  showColors.value = false
  initialize()
}, { immediate: true, deep: true })
onBeforeUnmount(() => { alive = false; sequence++; controller?.abort(); window.removeEventListener('beforeunload', beforeUnload) })
</script>

<template>
  <WorkPage class="semi-work-page" :title="title" :subtitle="preview?.production_order || choices[0]?.task_number || (route.query.plan_category === 'METAL' ? '金工' : route.query.plan_category === 'CUTTING' ? '裁剪' : '车缝')" section="receipt" back-to="/production-receipt">
    <div ref="receiptPage" class="page-stack semi-page" @keydown.down.enter="focusNextQuantity">
      <section v-if="result" class="section-card semi-success" role="status">
        <VanIcon name="passed" size="40" /><h2>{{ result.status === 'CONFIRMED' ? '仓库已确认入库' : '申请已提交，待仓库确认' }}</h2><strong>{{ result.receipt_number }}</strong>
        <p>{{ result.status === 'CONFIRMED' ? '原单已由仓库确认，请勿重复申请。' : '仓库在 ERP 确认后增加半成品库存。' }}</p>
        <p v-if="actionError" class="semi-error">{{ actionError }}</p><VanButton block type="primary" @click="router.push('/production-receipt')">返回生产入库</VanButton>
      </section>
      <template v-else>
        <div v-if="loading" class="semi-loading" role="status"><VanLoading>正在读取入库额度…</VanLoading></div>
        <section v-if="loadError" class="error-panel" role="alert">
          <p>{{ loadError }}</p>
          <VanButton v-if="sourceUnavailable && !pending" block @click="router.push('/production-receipt')">返回生产入库</VanButton>
          <VanButton v-else-if="scope && !storageBlocked && canView" block :disabled="saving || loading" @click="load()">重新加载</VanButton>
          <VanButton v-else-if="colorTask && !choices.length && canView" block :disabled="loading" @click="loadColors">重新加载</VanButton>
        </section>
        <section v-if="pending" class="section-card semi-pending" role="status"><strong>原提交待核对，填写内容已锁定</strong><p>{{ pending.payload.receipt_date }} · {{ pending.payload.other_products?.length ? (pending.payload.other_products.length + 1) + ' 款色' : pending.payload.lines.length + ' 项入库明细' }}</p><p>刷新或网络中断后继续使用原编号核对。<br />{{ pending.payload.request_id }}</p></section>
        <details v-if="preview" class="section-card semi-product">
            <summary><span><strong>{{ preview.product }}</strong><small>{{ preview.production_order }}</small></span><span class="semi-toggle">产品详情<VanIcon name="arrow-down" /></span></summary>
            <div class="semi-product-details"><p v-if="preview.product_number">产品编号：{{ preview.product_number }} · 货号：{{ preview.item_number || '未填写' }}</p><p v-if="preview.order_number || preview.schedule_number">订单：{{ preview.order_number || '未填写' }} · 计划：{{ preview.schedule_number || '未填写' }}</p><p v-if="preview.product_color">订单颜色：{{ preview.product_color }}</p><p>订单数量：{{ preview.order_quantity_display || [quantityText(preview.order_quantity), preview.product_unit].filter(Boolean).join(' ') }} · 入库人：{{ preview.actor }}</p></div>
        </details>
        <section v-else-if="choices.length && !loading" class="section-card semi-product"><strong>{{ productNames }}</strong></section>
        <section v-if="preview || choices.length" class="section-card semi-form">
          <button v-if="choices.length" type="button" class="semi-choice semi-color" :disabled="colorLocked"
            aria-label="选择入库颜色" aria-haspopup="dialog" @click="showColors = true">
            <span>颜色</span><span>{{ selectedColor?.name || '请选择颜色' }}<VanIcon v-if="choices.length > 1" name="arrow-down" /></span>
          </button>
          <button type="button" class="semi-choice semi-date" :disabled="!preview || locked" aria-label="选择收货日期" aria-haspopup="dialog" @click="openDate"><span>收货日期</span><span>{{ receiptDate || '—' }}<VanIcon name="calendar-o" /></span></button>
          <button v-if="pieces.length > 1 && !pending" type="button" class="semi-choice" :disabled="locked" aria-label="选择裁片" aria-haspopup="dialog" @click="openPieces">
            <span>选择裁片</span><span>{{ entryLines.length ? `已选 ${entryLines.length} 项` : '请选择裁片' }}<VanIcon name="arrow-down" /></span>
          </button>
          <VanField v-if="preview && !pending" class="semi-sets" label="订单套数" aria-label="订单套数" placeholder="填写套数"
            :model-value="setCount" inputmode="numeric" enterkeyhint="next" input-align="right" :error-message="setError"
            :disabled="locked || !fillable.length || showPieces" @update:model-value="changeSets">
            <template #button>套</template>
          </VanField>
          <p v-if="preview?.processing_state" class="semi-stage">加工状态：{{ preview.processing_state }} · 仓库确认后增加该阶段半成品库存</p>
        </section>
        <VanActionSheet v-if="choices.length > 1" v-model:show="showColors" title="选择入库颜色" :actions="colorOptions" cancel-text="取消" @select="selectColor" />
        <template v-if="preview">
          <section v-if="blockers.length" class="error-panel" role="alert"><p v-for="message in blockers" :key="message">{{ message }}</p></section>
          <section v-if="!hasAvailable && !blockers.length" class="section-card muted">当前暂无可入库数量，请查看各明细的数量依据。</section>
          <article v-for="line in entryLines" :key="line.bom_line_id" class="section-card semi-material" :data-line-id="line.bom_line_id">
            <div class="semi-material-heading"><strong>{{ semiLineName(line) }}</strong><span>{{ line.stage }}</span></div>
            <p v-if="line.parent_part_name" class="semi-material-spec">所属部位：{{ line.parent_part_name }}</p>
            <p class="semi-material-spec">{{ [line.specification || line.attributes.specification, line.attributes.material, line.attributes.color].filter(Boolean).join(' · ') || '规格未填写' }}</p>
            <div class="semi-quantities"><div><span>订单需求</span><b>{{ quantityText(line.required) }}</b></div><div><span>{{ preview.plan_category === 'SEWING' ? '累计入库/待确认' : '累计已提交' }}</span><b>{{ quantityText(line.received) }}</b></div><div class="semi-available"><span>本次可入</span><b>{{ line.metal_processing && !line.metal_processing.basis_ready ? '—' : quantityText(line.can_receive) }} <small>{{ line.attributes.unit_name }}</small></b></div></div>
            <VanField v-model="quantities[line.bom_line_id]" class="semi-quantity" label="本次入库" type="text" inputmode="numeric" enterkeyhint="next" :placeholder="available(line) ? '请输入数量' : '暂无可入'" :formatter="value => formatSemiQuantity(value, quantities[line.bom_line_id] || '')" :disabled="locked || !available(line)" :aria-label="`${semiLineName(line)}本次入库数量`" :error-message="semiLineError(preview, line, quantities[line.bom_line_id] || '')"><template #button><span>{{ line.attributes.unit_name }}</span></template></VanField>
            <p v-if="line.metal_processing?.blockers.length" class="semi-error">{{ line.metal_processing.blockers.join('；') }}</p>
            <p v-if="line.metal_processing?.future_blockers.length" class="semi-error">{{ line.metal_processing.future_blockers.join('；') }}</p>
            <p v-if="line.processing_not_enabled_reason" class="semi-error">{{ line.processing_not_enabled_reason }}</p>
            <details class="semi-details"><summary>材料详情与数量依据<VanIcon name="arrow-down" /></summary>
              <p><template v-if="line.usage">单位用量：{{ line.usage }} · </template>加工状态：{{ line.stage }}</p>
              <p v-if="line.attributes.category">类别：{{ line.attributes.category }}</p>
              <p v-if="line.attributes.tube_diameter || line.attributes.tube_thickness || line.attributes.cutting_length_mm">管径：{{ line.attributes.tube_diameter || '—' }} · 管厚：{{ line.attributes.tube_thickness || '—' }} · 下料长度：{{ line.attributes.cutting_length_mm ?? '—' }} mm</p>
              <p v-if="line.attributes.thickness">厚度：{{ line.attributes.thickness }}</p>
              <template v-for="(snapshot, index) in [line.input_material_selection_snapshot, line.output_material_selection_snapshot]" :key="index"><div v-if="snapshot?.name" class="semi-snapshot"><strong>{{ index === 0 ? '投入材料' : '入库半成品' }}：{{ snapshot.name }}</strong><p v-if="snapshot.processing_stage">加工状态：{{ snapshot.processing_stage }}</p><p v-for="(value, name) in snapshot.attributes" :key="name">{{ semiAttributeLabels[name] || name }}：{{ value }}</p></div></template>
              <template v-if="line.metal_processing"><p>实领投入 {{ quantityText(line.metal_processing.issued) }} · 最低报工 {{ quantityText(line.metal_processing.reported_minimum) }} · 首次产出上限 {{ quantityText(line.metal_processing.first_output_limit) }} {{ line.attributes.unit_name }}</p><p>已外发 {{ quantityText(line.metal_processing.dispatched) }} · 已预留 {{ quantityText(line.metal_processing.reserved) }} · 当前余量 {{ quantityText(line.metal_processing.current_remaining) }} {{ line.attributes.unit_name }}</p><p v-for="operation in line.metal_processing.operations" :key="operation.work_item_id">{{ operation.name }}：已报 {{ quantityText(operation.quantity) }} {{ line.attributes.unit_name }}</p><p v-for="scheme in line.metal_processing.schemes" :key="scheme.id">加工依据：{{ scheme.scheme_number }} · V{{ scheme.version }} · {{ scheme.effective_from }} 生效</p><p>核算截至：{{ line.metal_processing.as_of }}</p></template>
              <template v-else><p>累计数量含外发同阶段入库和厂内入库（含待确认），可入数量还会扣除已直发及待发预留。</p><p v-if="line.directly_committed != null">已直发及待发预留：{{ quantityText(line.directly_committed) }} {{ line.attributes.unit_name }}</p><p v-if="line.input_remaining != null">原料剩余：{{ quantityText(line.input_remaining) }}</p><p v-if="line.input_supported != null">原料支持数量：{{ quantityText(line.input_supported) }}</p></template>
            </details>
          </article>
          <section v-if="preview.excluded.length" class="section-card semi-excluded"><strong>以下明细不在本次入库范围</strong><p v-for="name in preview.excluded" :key="name">{{ name }}</p></section>
          <details class="section-card semi-extra"><summary>备注<span class="muted">选填<VanIcon name="arrow-down" /></span></summary><VanField v-model="remark" type="textarea" label="备注" placeholder="有特殊要求再填写" maxlength="2000" autosize :disabled="locked" /></details>
          <VanButton block :disabled="saving || loading || storageBlocked" @click="load()">刷新入库额度</VanButton>
        </template>
        <section v-if="actionError" class="error-panel" role="alert">{{ actionError }}</section>
      </template>
    </div>
    <template v-if="!result && (preview || pending)" #footer><p class="semi-footer-note">{{ footerText }} · 仓库分配库区并确认后入库</p><VanButton block type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">{{ pending ? '核对本次提交' : '提交入库申请' }}</VanButton></template>
    <VanPopup v-model:show="showPieces" position="bottom" round teleport="body" class="semi-popup" safe-area-inset-bottom
      role="dialog" aria-modal="true" aria-label="选择裁片" @keydown.esc="showPieces = false">
      <div class="piece-actions"><strong>选择裁片</strong><VanButton size="small" plain @click="showPieces = false">取消</VanButton></div>
      <div class="piece-list">
        <section v-for="[parent, lines] in pieceGroups" :key="parent" role="group" :aria-label="parent">
          <strong>{{ parent }}</strong>
          <label v-for="line in lines" :key="line.bom_line_id">
            <input v-model="pieceDraft" type="checkbox" :value="line.bom_line_id" :aria-label="`${parent} · ${semiLineName(line)}`">
            <span>{{ semiLineName(line) }}<small>{{ [line.specification || line.attributes.specification, line.attributes.material, line.attributes.color].filter(Boolean).join(' · ') }}</small></span>
          </label>
        </section>
      </div>
      <div class="piece-actions"><span>已选 {{ pieceDraft.size }} 项</span><VanButton type="primary" :disabled="locked" @click="applyPieces">确定</VanButton></div>
    </VanPopup>
    <VanPopup v-model:show="showDate" position="bottom" round teleport="body" class="semi-popup"><VanDatePicker v-model="pickerDate" title="收货日期" :columns-type="['year', 'month', 'day']" :min-date="minDate" :max-date="maxDate" :formatter="formatDate" @confirm="confirmDate" @cancel="showDate = false" /></VanPopup>
  </WorkPage>
</template>

<style scoped>
.semi-work-page :deep(.work-header .van-nav-bar__content) { height: 48px; }
.semi-work-page :deep(.work-heading) { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
.semi-work-page :deep(.work-heading h1) { font-size: 18px; }
.semi-work-page :deep(.work-heading p) { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.semi-work-page :deep(.work-content) { padding: 10px 12px; }
.semi-page { gap: 10px; }
.semi-page .section-card { padding: 12px; border-radius: 12px; }
.semi-page p { margin-block: 6px; overflow-wrap: anywhere; }
.semi-product summary, .semi-extra summary { display: flex; align-items: center; justify-content: space-between; gap: 8px; list-style: none; cursor: pointer; }
summary::-webkit-details-marker { display: none; }
.semi-product summary > span:first-child { min-width: 0; }
.semi-product summary strong { display: block; font-size: 16px; overflow-wrap: anywhere; }
.semi-product summary small { display: block; color: var(--mobile-muted); margin-top: 3px; }
.semi-toggle, .semi-extra summary > span { display: flex; align-items: center; gap: 4px; white-space: nowrap; color: var(--mobile-muted); font-size: 12px; }
.semi-product-details { margin-top: 10px; border-top: 1px solid var(--mobile-border); padding-top: 4px; color: var(--mobile-muted); font-size: 13px; }
.semi-page .semi-form { padding-block: 0; }
.semi-sets { padding: 8px 0; align-items: center; border-top: 1px solid var(--mobile-border); background: transparent; }
.semi-sets :deep(.van-field__label) { width: 5em; color: var(--mobile-text); }
.semi-sets :deep(.van-field__body) { min-height: 42px; padding: 0 10px; border: 1px solid #9aafca; border-radius: 8px; color: var(--mobile-muted); transform-origin: right center; }
.semi-sets :deep(input) { font-size: 17px; font-weight: 600; }
.semi-sets :deep(input::placeholder) { font-size: 14px; font-weight: 400; }
.semi-sets:focus-within :deep(.van-field__body) { border-color: var(--mobile-primary); box-shadow: 0 0 0 2px color-mix(in srgb, var(--mobile-primary) 18%, transparent); transform: scale(1.03); }
@media (prefers-reduced-motion: no-preference) { .semi-sets :deep(.van-field__body) { transition: transform 140ms ease-out; } }
.semi-stage { padding-bottom: 8px; color: var(--mobile-muted); font-size: 13px; }
.semi-choice { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; width: 100%; padding: 8px 0; border: 0; border-top: 1px solid var(--mobile-border); background: transparent; color: var(--mobile-text); font: inherit; font-size: 14px; text-align: left; }
.semi-choice:first-child { border-top: 0; }
.semi-choice > span:first-child { flex-shrink: 0; }
.semi-choice > span:last-child { display: flex; align-items: center; justify-content: flex-end; gap: 8px; min-width: 0; text-align: right; overflow-wrap: anywhere; }
.semi-choice .van-icon { flex-shrink: 0; color: var(--mobile-muted); }
.semi-choice:disabled { color: var(--mobile-muted); }
.semi-material-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.semi-material-heading strong { font-size: 18px; font-weight: 700; overflow-wrap: anywhere; }
.semi-material-heading span { flex-shrink: 0; color: #166534; background: #dcfce7; border-radius: 4px; padding: 2px 6px; font-size: 12px; font-weight: 600; }
.semi-material-spec { font-size: 13px; color: var(--mobile-muted); }
.semi-quantities { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 10px 0; }
.semi-quantities > div { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.semi-quantities span { color: var(--mobile-muted); font-size: 12px; }
.semi-quantities b { font-size: 16px; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.semi-quantities small { font-size: 12px; font-weight: 400; }
.semi-available b { color: var(--mobile-primary); }
.semi-quantity { padding: 0; border: 0; background: transparent; align-items: center; }
.semi-quantity::after { border: 0; }
.semi-quantity :deep(.van-field__label) { width: 4em; color: var(--mobile-text); font-weight: 600; }
.semi-quantity :deep(.van-field__value) { min-width: 0; }
.semi-quantity :deep(.van-field__body) { min-height: 44px; padding: 0 10px; border: 1px solid #9aafca; border-radius: 8px; background: var(--mobile-surface); }
.semi-quantity :deep(.van-field__body:focus-within) { border-color: var(--mobile-primary); }
.semi-quantity.van-field--disabled :deep(.van-field__body) { border-color: var(--mobile-border); background: var(--mobile-canvas); }
.semi-quantity :deep(.van-field__control) { min-height: 42px; color: var(--mobile-text); font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
.semi-quantity :deep(.van-field__control::placeholder) { font-size: 14px; color: var(--mobile-muted); font-weight: 400; }
.semi-quantity :deep(.van-field__control:disabled) { color: var(--mobile-muted); -webkit-text-fill-color: var(--mobile-muted); }
.semi-quantity :deep(.van-field__button) { white-space: nowrap; color: var(--mobile-muted); font-size: 14px; }
.semi-details { margin-top: 8px; color: var(--mobile-muted); font-size: 13px; }
.semi-details summary { display: flex; justify-content: space-between; align-items: center; min-height: 28px; cursor: pointer; list-style: none; }
.semi-details p { line-height: 1.6; }
.semi-snapshot { padding-top: 8px; border-top: 1px solid var(--mobile-border); }
.semi-extra { font-size: 14px; }
.semi-extra :deep(.van-cell) { padding: 10px 0; }
.semi-error { color: var(--van-danger-color, #b42318); font-size: 13px; }
.semi-pending { color: #92400e; background: #fffbeb !important; font-size: 13px; }
.semi-excluded { font-size: 13px; color: var(--mobile-muted); }
.semi-loading { padding: 24px; text-align: center; }
.semi-footer-note { margin: 0 0 8px; color: var(--mobile-muted); font-size: 13px; text-align: center; }
.semi-success { text-align: center; }
.semi-success > .van-icon { color: var(--mobile-primary); }
.semi-success h2 { font-size: 20px; }
.semi-success .van-button { margin-top: 16px; }
.semi-popup { width: min(100%, 640px); left: 0; right: 0; margin-inline: auto; }
.piece-actions { display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; }
.piece-list { max-height: 52dvh; overflow-y: auto; overscroll-behavior: contain; }
.piece-list strong { display: block; padding: 6px 16px; background: var(--mobile-canvas); }
.piece-list label { display: flex; gap: 12px; align-items: center; min-height: 48px; padding: 6px 16px; border-bottom: 1px solid var(--mobile-border); }
.piece-list input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--mobile-primary); }
.piece-list small { display: block; color: var(--mobile-muted); }
.semi-choice:focus-visible, summary:focus-visible { outline: 2px solid var(--mobile-primary); outline-offset: 2px; }
</style>
