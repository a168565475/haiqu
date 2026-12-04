<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { Button as VanButton, Icon as VanIcon, Loading as VanLoading, Popup as VanPopup, showSuccessToast } from 'vant'
import 'vant/es/button/style'
import 'vant/es/icon/style'
import 'vant/es/popup/style'
import 'vant/es/loading/style'
import 'vant/es/toast/style'
import { fetchSewingPickupTargets, submitProcessorPickup } from '@/api/outsourcingMobile'
import OutsourcingSelect from '@/components/OutsourcingSelect.vue'
import { useSafeSubmit } from '@/kit/useSafeSubmit'
import { useAuthStore } from '@/stores/auth'
import type { MobileOutsourcingDetail, ProcessorPickupSubmitInput, SewingPickupTarget } from '@/types/outsourcingMobile'
import { errorMessage } from '@/utils/errors'
import { displayProductColor, displayQuantity } from '@/utils/planDisplay'
import { printingPickupKey } from '@/utils/printingPickup'
import { shanghaiToday } from '@/utils/reporting'

const props = defineProps<{
  show: boolean
  printOrder: MobileOutsourcingDetail
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'submitted': [receipt: string]
}>()

const auth = useAuthStore()
const loadingTargets = ref(false)
const targetError = ref('')
const targets = ref<SewingPickupTarget[]>([])
const selectedKey = ref('')
const dispatchDate = ref(shanghaiToday())
const remark = ref('')
const quantities = reactive<Record<string, string>>({})
const validationError = ref('')
const { submitting, submitError, uncertain, conflict, resetAttempt, execute } = useSafeSubmit('拉货登记未完成，请核对后重试')
const pending = ref<ProcessorPickupSubmitInput | null>(null)
const storageKey = computed(() => printingPickupKey(auth.user?.id, props.printOrder.id))
const locked = computed(() => submitting.value || conflict.value || Boolean(pending.value))
const targetKey = (target: SewingPickupTarget) => `${target.planId}/${target.factoryId}`
const targetOptions = computed(() => targets.value.map(target => ({
  value: targetKey(target),
  label: target.factoryNames.join('、') || '车缝外协厂',
  description: target.orderNumber,
})))
const activeTarget = computed(() => pending.value?.target ?? targets.value.find(item => targetKey(item) === selectedKey.value) ?? null)
const sourceFactories = computed(() => {
  const lines = activeTarget.value?.pieces.map(piece => piece.processor_source?.factory_name)
    ?? props.printOrder.lines.map(line => line.factory_name)
  return [...new Set(lines.filter(Boolean))]
})

const draftTotal = computed(() => {
  const totals = new Map<string, number>()
  for (const piece of activeTarget.value?.pieces ?? []) {
    const raw = quantities[piece.component_identity]?.trim()
    if (!raw || raw === '0') continue
    if (!/^\d+$/.test(raw) || Number(raw) <= 0 || Number(raw) > Number(piece.max_quantity)) return '—'
    totals.set(piece.unit, (totals.get(piece.unit) ?? 0) + Number(raw))
  }
  return [...totals].map(([unit, amount]) => `${amount} ${unit}`).join('、') || '0'
})
let controller: AbortController | undefined

function prefillFromTarget(target: SewingPickupTarget | null) {
  for (const key of Object.keys(quantities)) delete quantities[key]
  validationError.value = ''
  resetAttempt()
  if (!target) return
  for (const piece of target.pieces) {
    quantities[piece.component_identity] = ''
  }
}

async function loadTargets() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  loadingTargets.value = true
  targetError.value = ''
  targets.value = []
  try {
    const raw = sessionStorage.getItem(storageKey.value)
    pending.value = raw ? JSON.parse(raw) : null
    if (pending.value) {
      const saved = pending.value
      targets.value = [saved.target]
      selectedKey.value = targetKey(saved.target)
      dispatchDate.value = saved.actualDispatchDate
      remark.value = saved.remark
      for (const line of saved.lines) quantities[line.component_identity] = line.quantity
      return
    }
    const list = await fetchSewingPickupTargets({
      printOrder: props.printOrder,
      hasPermission: auth.hasPermission,
      generation: auth.generation,
      signal: current.signal,
    })
    if (current.signal.aborted) return
    targets.value = list
    selectedKey.value = list.length === 1 ? targetKey(list[0]) : ''
    prefillFromTarget(activeTarget.value)
  } catch (error) {
    if (current.signal.aborted) return
    targetError.value = errorMessage(error, '可接收的车缝外发单读取失败，请重试')
  } finally {
    if (controller === current) loadingTargets.value = false
  }
}

watch(
  () => props.show,
  open => {
    if (open) {
      dispatchDate.value = shanghaiToday()
      remark.value = ''
      void loadTargets()
    } else controller?.abort()
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())

function chooseTarget(key: string) {
  if (locked.value || selectedKey.value === key) return
  selectedKey.value = key
  prefillFromTarget(activeTarget.value)
}

function fillAllAvailable() {
  const target = activeTarget.value
  if (!target) return
  validationError.value = ''
  resetAttempt()
  for (const piece of target.pieces) {
    quantities[piece.component_identity] = String(Math.floor(Number(piece.max_quantity || 0)))
  }
}

function onQuantityInput(identity: string, value: string) {
  quantities[identity] = value
  const piece = activeTarget.value?.pieces.find(item => item.component_identity === identity)
  validationError.value = piece && Number(value) > Number(piece.max_quantity)
    ? `「${piece.part_name}」本次最多可拉 ${displayQuantity(piece.max_quantity)} ${piece.unit}` : ''
  resetAttempt()
}

async function submit() {
  const target = activeTarget.value
  if (!target) return
  validationError.value = ''

  if (!dispatchDate.value) {
    validationError.value = '请选择拉货日期'
    return
  }
  const lines: Array<{ component_identity: string; quantity: string; print_order_line_id: string }> = []
  for (const piece of target.pieces) {
    const raw = (quantities[piece.component_identity] ?? '').trim()
    if (!raw || raw === '0') continue
    if (!/^\d+$/.test(raw) || Number(raw) <= 0) {
      validationError.value = `「${piece.part_name}」请填写正整数拉货数量`
      return
    }
    const max = Math.floor(Number(piece.max_quantity || 0))
    if (Number(raw) > max) {
      validationError.value = `「${piece.part_name}」本次最多可拉 ${max} ${piece.unit}`
      return
    }
    const printLineId = piece.processor_source?.order_line_id
    if (!printLineId) {
      validationError.value = `「${piece.part_name}」缺少原丝印单明细关联，请刷新重试`
      return
    }
    lines.push({
      component_identity: piece.component_identity,
      quantity: raw,
      print_order_line_id: printLineId,
    })
  }

  if (!lines.length) {
    validationError.value = '请至少填写一项本次实际拉走的裁片数量'
    return
  }

  const key = storageKey.value
  const done = await execute(async clientRequestId => {
    const attempt = pending.value ?? { target, clientRequestId, actualDispatchDate: dispatchDate.value, remark: remark.value.trim(), lines }
    sessionStorage.setItem(key, JSON.stringify(attempt))
    pending.value = attempt
    return submitProcessorPickup(attempt)
  })
  if (done || !uncertain.value) {
    sessionStorage.removeItem(key)
    pending.value = null
  }
  if (done) {
    const receipt = `已拉 ${draftTotal.value} → ${target.factoryNames.join('、')}`
    window.dispatchEvent(new CustomEvent('mobile-outsourcing-updated', {
      detail: { printId: props.printOrder.id, printGroupId: props.printOrder.sewing_group_id, sewingId: target.planId, sewingGroupId: target.sewingGroupId },
    }))
    showSuccessToast('拉货交接已登记')
    emit('update:show', false)
    emit('submitted', receipt)
  }
}
</script>

<template>
  <VanPopup
    :show="show" position="bottom" teleport="body" class="pickup-page drawer-shell"
    aria-label="登记拉货" aria-modal="true" :tabindex="0"
    :close-on-click-overlay="!submitting"
    @update:show="emit('update:show', $event)"
    @keydown.esc="!submitting && emit('update:show', false)"
  >
    <header class="pickup-heading">
      <button type="button" class="pickup-back" aria-label="返回丝印外发" :disabled="submitting" @click="emit('update:show', false)">
        <VanIcon name="arrow-left" size="20" />丝印外发
      </button>
      <h2>登记拉货</h2>
    </header>

    <div class="pickup-scroll">
      <div class="pickup-order">
        <h3>{{ printOrder.task_number }}</h3>
        <p>{{ [printOrder.product_name, displayProductColor(printOrder.color)].filter(Boolean).join(' · ') }}</p>
      </div>

      <p v-if="validationError || submitError || targetError" role="alert" class="error-panel">
        {{ validationError || submitError || targetError }}
      </p>
      <p v-if="pending && !submitting" role="status">上次登记结果待核对。重试会使用同一笔登记编号。</p>
      <button v-if="targetError || conflict" class="action-link" type="button" @click="loadTargets">重新读取去向和余量</button>
      <div v-if="loadingTargets" class="pickup-state"><VanLoading size="22">正在读取去向和可拉余量…</VanLoading></div>
      <p v-else-if="!targets.length && !targetError" class="pickup-state">这个颜色暂无可接收的车缝单，或裁片已经交完。</p>

      <template v-else-if="targets.length">
        <dl class="pickup-route">
          <dt>从</dt>
          <dd>{{ sourceFactories.join('、') || '—' }}</dd>
          <dt>送到</dt>
          <dd class="destination">
            <OutsourcingSelect compact label="接收加工厂和车缝单" placeholder="选择接收车缝单"
              :model-value="selectedKey" :options="targetOptions" :disabled="locked" @update:model-value="chooseTarget" />
            <span v-if="activeTarget" class="target-code">{{ activeTarget.orderNumber }}</span>
          </dd>
        </dl>

        <template v-if="activeTarget">
          <div class="piece-section-heading">
            <h3>本次拉走</h3>
            <button class="action-link" type="button" :disabled="locked" @click="fillAllAvailable">全部填入</button>
          </div>
          <article v-for="piece in activeTarget.pieces" :key="piece.component_identity" class="piece-row">
            <div class="piece-meta">
              <strong>{{ piece.part_name }}</strong>
              <span v-if="sourceFactories.length > 1">{{ piece.processor_source?.factory_name }}</span>
              <span>可拉 {{ displayQuantity(piece.max_quantity) }} {{ piece.unit }}</span>
            </div>
            <label class="piece-input-wrap">
              <input
                :value="quantities[piece.component_identity] ?? ''" type="text" inputmode="numeric"
                :aria-label="`${piece.part_name}本次拉走数量`" placeholder="填写" :disabled="locked"
                @input="onQuantityInput(piece.component_identity, ($event.target as HTMLInputElement).value)"
              >
              <span>{{ piece.unit }}</span>
            </label>
          </article>
          <p class="pickup-line pickup-total"><strong>合计</strong><strong>{{ draftTotal }}</strong></p>
          <label class="pickup-line pickup-date">
            <span>拉货日期</span>
            <input v-model="dispatchDate" type="date" :disabled="locked">
          </label>
          <label class="pickup-remark">
            <span>备注（选填）</span>
            <input v-model="remark" type="text" maxlength="200" :disabled="locked">
          </label>
        </template>
      </template>
    </div>

    <footer class="drawer-footer">
      <span class="footer-total">本次 <strong aria-live="polite">{{ draftTotal }}</strong></span>
      <VanButton type="primary" :loading="submitting" :disabled="loadingTargets || !activeTarget || conflict || submitting" @click="submit">
        {{ pending ? '核对并重试原登记' : '确认登记' }}
      </VanButton>
    </footer>
  </VanPopup>
</template>

<style scoped>
.pickup-page {
  --pickup-ink: #101f3e;
  --pickup-muted: #526174;
  --pickup-rule: #e4eaf0;
  --pickup-blue: #0865f4;
  display: flex;
  flex-direction: column;
  inset-inline: 0;
  width: min(100%, 640px);
  height: 100dvh;
  max-height: 100dvh;
  margin-inline: auto;
  padding: 0;
  overflow: hidden;
  background: white;
  color: var(--pickup-ink);
  font-variant-numeric: tabular-nums;
}
.pickup-heading {
  flex: none;
  padding: max(8px, env(safe-area-inset-top)) 20px 16px;
  background: linear-gradient(115deg, #edf5ff, #dcecff);
}
.pickup-heading h2 { margin: 4px 0 0; font-size: 32px; font-weight: 750; line-height: 1.2; letter-spacing: -.035em; }
.pickup-back { display: inline-flex; align-items: center; gap: 7px; min-height: 44px; padding: 0; border: 0; color: inherit; background: transparent; font-size: 17px; font-weight: 600; }
.pickup-scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 20px 12px; overflow-wrap: anywhere; }
.pickup-order { padding: 18px 0 14px; border-bottom: 1px solid var(--pickup-rule); }
.pickup-order h3 { margin: 0; font-size: 25px; font-weight: 750; line-height: 1.25; letter-spacing: -.025em; }
.pickup-order p { margin: 4px 0 0; color: var(--pickup-muted); font-size: 16px; }
.pickup-state { text-align: center; color: var(--pickup-muted); padding: 28px 4px; }
.pickup-route { display: grid; grid-template-columns: max-content minmax(0, 1fr); align-items: center; gap: 6px 12px; margin: 0; padding: 12px 0; border-bottom: 1px solid var(--pickup-rule); }
.pickup-route dt { color: var(--pickup-muted); font-size: 15px; }
.pickup-route dd { margin: 0; min-width: 0; font-weight: 600; }
.destination { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 8px; }
.target-code { font-size: 14px; font-weight: 450; color: var(--pickup-muted); }
.piece-section-heading, .piece-row, .pickup-line, .drawer-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.piece-section-heading { margin-top: 10px; }
.piece-section-heading h3 { margin: 0; font-size: 21px; font-weight: 700; }
.piece-section-heading .action-link { padding-inline: 0; color: var(--pickup-blue); }
.piece-row, .pickup-line { padding: 10px 0; border-bottom: 1px solid var(--pickup-rule); }
.piece-meta { display: grid; gap: 2px; min-width: 0; }
.piece-meta strong { font-size: 17px; }
.piece-meta span, .pickup-remark { font-size: 15px; color: var(--pickup-muted); }
.piece-input-wrap { display: flex; align-items: center; gap: 8px; flex: none; max-width: 48%; }
.piece-input-wrap input, .pickup-remark input { min-width: 0; height: 44px; padding: 0 11px; border: 1px solid #b9c9de; border-radius: 7px; background: #fff; color: var(--pickup-ink); }
.piece-input-wrap input { width: 110px; max-width: 100%; font-weight: 600; }
.piece-input-wrap input::placeholder { color: #68778a; font-weight: 400; }
.pickup-line { margin: 0; min-height: 46px; }
.pickup-total strong:last-child { font-size: 20px; }
.pickup-date input { min-width: 0; max-width: 65%; min-height: 38px; border: 0; padding: 0; background: transparent; color: inherit; text-align: end; }
.pickup-remark { display: grid; gap: 6px; padding-top: 10px; }
.pickup-remark input { width: 100%; font-size: 16px; }
.drawer-footer { flex: none; margin: 6px 12px max(8px, env(safe-area-inset-bottom)); padding: 8px 10px 8px 14px; border-radius: 10px; background: #eff5ff; }
.footer-total { min-width: 0; overflow-wrap: anywhere; }
.footer-total strong { margin-inline-start: 4px; font-size: 20px; }
.drawer-footer .van-button { flex: none; min-width: 42%; max-width: 63%; min-height: 46px; height: auto; border: 0; border-radius: 9px; background: var(--pickup-blue); font-size: 17px; font-weight: 600; }
</style>
