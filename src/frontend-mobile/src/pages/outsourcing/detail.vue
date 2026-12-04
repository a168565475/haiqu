<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button as VanButton, Empty as VanEmpty, Icon as VanIcon, Loading as VanLoading } from 'vant'
import 'vant/es/button/style'
import 'vant/es/empty/style'
import 'vant/es/icon/style'
import 'vant/es/loading/style'
import { fetchMobileOutsourcingDetail } from '@/api/outsourcingMobile'
import OutsourcingSelect from '@/components/OutsourcingSelect.vue'
import PrintingPickupDrawer from '@/components/PrintingPickupDrawer.vue'
import { isTemporaryUpstreamError } from '@/kit/useMobileList'
import {
  canEnterPrintingOutsourcing,
  canEnterSewingOutsourcing,
  canTransferPrintedPieces,
} from '@/registry/modules'
import { useAuthStore } from '@/stores/auth'
import type { MobileOutsourcingDetail } from '@/types/outsourcingMobile'
import { errorMessage } from '@/utils/errors'
import { displayProductColor, displayQuantity } from '@/utils/planDisplay'
import { decimalUnits, unitsText } from '@/utils/materialQuantities'
import { printingPickupKey } from '@/utils/printingPickup'
import { shanghaiToday } from '@/utils/reporting'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const orderId = computed(() => (typeof route.query.id === 'string' ? route.query.id : ''))
const craftCode = computed<'SEWING' | 'SCREEN_PRINTING'>(() =>
  route.query.craft === 'SCREEN_PRINTING' ? 'SCREEN_PRINTING' : 'SEWING',
)
const detailAccess = computed(() => (typeof route.query.access === 'string' ? route.query.access : ''))
const backTo = computed(() => (craftCode.value === 'SCREEN_PRINTING' ? '/outsourcing/printing' : '/outsourcing/sewing'))
const isSewing = computed(() => craftCode.value === 'SEWING')
const craftTitle = computed(() => isSewing.value ? '车缝外发' : '丝印外发')
const pageTitle = computed(() => isSewing.value && route.query.focus === 'receipts' ? '回货记录' : craftTitle.value + '详情')

const allowed = computed(() =>
  craftCode.value === 'SEWING'
    ? canEnterSewingOutsourcing(auth.hasPermission)
    : canEnterPrintingOutsourcing(auth.hasPermission),
)

const detail = ref<MobileOutsourcingDetail | null>(null)
const loading = ref(false)
const loadError = ref('')
const pickupOpen = ref(false)
const pickupReceipt = ref('')
const pendingPickup = ref(false)
const memberSelect = ref<InstanceType<typeof OutsourcingSelect>>()
let restoreMemberFocus = false
let controller: AbortController | null = null
const legacyProductId = ref('')
const legacyProducts = computed(() => isSewing.value ? detail.value?.legacy_products : undefined)
const colorOptions = computed(() => {
  if (legacyProducts.value) return [
    { value: '', label: '整单' }, ...legacyProducts.value.map(product => ({ value: product.id, label: product.label })),
  ]
  return (detail.value?.sewing_products ?? []).map(member => ({
    value: member.id, label: [member.product_name, member.product_color_display].filter(Boolean).join(' · '),
  }))
})
const selectedMember = computed({
  get: () => legacyProducts.value ? legacyProductId.value : orderId.value,
  set: (id: string) => {
    if (legacyProducts.value) {
      legacyProductId.value = id
      return
    }
    restoreMemberFocus = Boolean(memberSelect.value?.hasFocus())
    void router.replace({ path: route.path, query: { ...route.query, id } })
  },
})
const sharedMaterialRecords = computed(() => detail.value?.group_records?.filter(record => record.materials.length) ?? [])
const visibleLines = computed(() => {
  const lines = detail.value?.lines ?? []
  return legacyProductId.value ? lines.filter(line => line.legacy_product_id === legacyProductId.value) : lines
})
const factories = computed(() => [...new Set(visibleLines.value.map(line => line.factory_name).filter(Boolean))].join('、'))

// 部位的回货单位可能不同，不能直接展示跨单位的 total_received_quantity。
function receivedByUnit(lines: ReadonlyArray<{received_quantity?: string; unit?: string}>) {
  const totals = new Map<string, bigint>()
  for (const line of lines) {
    const quantity = decimalUnits(line.received_quantity)
    if (quantity === null || !line.unit) return ''
    totals.set(line.unit, (totals.get(line.unit) ?? 0n) + quantity)
  }
  return [...totals].map(([unit, quantity]) => `${unitsText(quantity)} ${unit}`).join('、')
}

const receivedTotal = computed(() => {
  const totals = detail.value?.plan_summary?.quantity_totals
  if (totals?.length) return totals.map(row => `${displayQuantity(row.received_quantity)} ${row.unit}`).join('、')
  return receivedByUnit(visibleLines.value)
})
const receipts = computed(() => {
  const unitByLine = new Map(visibleLines.value.map(line => [line.id, line.unit]))
  const currentYear = shanghaiToday().slice(0, 4)
  return [...(detail.value?.receipt_records ?? [])]
    .sort((a, b) => b.receipt_date.localeCompare(a.receipt_date))
    .map(record => {
      const lines = record.lines.filter(line => !legacyProductId.value || unitByLine.has(line.order_line_id))
        .map(line => ({...line, unit: line.unit || unitByLine.get(line.order_line_id)}))
      const [year, month, day] = record.receipt_date.split('-')
      const dateLabel = (year === currentYear ? '' : year + '年') + month + '月' + day + '日'
      return {...record, dateLabel, lines, received: receivedByUnit(lines)}
    }).filter(record => !legacyProductId.value || record.lines.length)
})

// 丝印单达到完工标准后，加发的裁片仍可能留在丝印厂。
const canShowPickup = computed(() =>
  Boolean(
    craftCode.value === 'SCREEN_PRINTING'
      && canTransferPrintedPieces(auth.hasPermission)
      && detail.value
      && detail.value.screen_print_pieces
      && detail.value.permissions?.can_dispatch
      && detail.value.status !== 'CANCELLED'
      && (pendingPickup.value || detail.value.lines.some(line => Number(line.receivable_quantity) > 0)),
  ),
)

async function load(openDrawerAfterLoad = false) {
  if (!allowed.value || !orderId.value) return
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  loadError.value = ''
  try {
    const data = await fetchMobileOutsourcingDetail({
      id: orderId.value,
      detailAccess: detailAccess.value,
      warehouse: route.query.warehouse === '1' ? true : undefined,
      hasPermission: auth.hasPermission,
      signal: current.signal,
    })
    if (current.signal.aborted) return
    detail.value = data
    syncPendingPickup()
    if (openDrawerAfterLoad && canShowPickup.value) {
      pickupOpen.value = true
    }
    if (restoreMemberFocus) {
      restoreMemberFocus = false
      await nextTick()
      if (document.activeElement === document.body) memberSelect.value?.focus()
    }
  } catch (error) {
    if (current.signal.aborted) return
    loadError.value = isTemporaryUpstreamError(error)
      ? '单据资料暂时无法读取，请稍后重试'
      : errorMessage(error, '外发单详情加载失败，请重试')
  } finally {
    if (controller === current) loading.value = false
  }
}

watch(() => route.fullPath, () => {
  controller?.abort()
  detail.value = null
  legacyProductId.value = ''
  pickupOpen.value = false
  pickupReceipt.value = ''
  void load(route.query.pickup === '1')
}, { immediate: true })

function pickupSubmitted(message: string) {
  pickupReceipt.value = message
  pendingPickup.value = false
  pickupOpen.value = false
  void load()
}

function syncPendingPickup() {
  pendingPickup.value = Boolean(detail.value?.screen_print_pieces
    && sessionStorage.getItem(printingPickupKey(auth.user?.id, detail.value.id)))
}
watch(pickupOpen, open => { if (!open) syncPendingPickup() })

function returnToList() {
  const previous = router.options.history.state.back
  if (typeof previous === 'string' && previous.split('?')[0] === backTo.value) router.back()
  else void router.replace(backTo.value)
}
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="work-page outsourcing-detail">
    <header class="detail-header">
      <button type="button" class="return-link" @click="returnToList">
        <VanIcon name="arrow-left" aria-hidden="true" /> {{ craftTitle }}
      </button>
      <h1>{{ pageTitle }}</h1>
    </header>

    <main class="detail-body" :aria-busy="loading">
      <p v-if="pickupReceipt" role="status" class="pickup-notice">{{ pickupReceipt }}</p>
      <VanEmpty v-if="!allowed" :description="`当前账号没有查看${craftTitle}的权限`" />
      <VanEmpty v-else-if="!orderId" description="缺少外发单编号，请返回列表重新选择" />
      <div v-else-if="loading && !detail" class="detail-loading" role="status"><VanLoading size="24">正在读取外发单进度…</VanLoading></div>
      <div v-else-if="loadError" class="error-panel" role="alert">
        <p>{{ loadError }}</p>
        <VanButton size="small" plain @click="load(false)">重新加载</VanButton>
      </div>

      <template v-else-if="detail">
        <header class="detail-task-head">
          <h2>{{ detail.task_number || detail.order_number }}</h2>
          <p v-if="factories">{{ factories }}</p>
          <OutsourcingSelect v-if="colorOptions.length > 1" ref="memberSelect" v-model="selectedMember"
            class="member-picker" label="产品颜色" :options="colorOptions" />
          <p v-else class="single-product">{{ [detail.product_name, displayProductColor(detail.color), detail.specification].filter(Boolean).join(' · ') }}</p>
        </header>

        <section v-if="isSewing || receipts.length" class="receipts">
          <div v-if="receivedTotal" class="receipt-total">
            <span>累计已回</span><strong>{{ receivedTotal }}</strong>
          </div>
          <h3>分批回货</h3>
          <ol v-if="receipts.length" class="receipt-timeline">
            <li v-for="rec in receipts" :key="rec.id">
              <details>
                <summary>
                  <time :datetime="rec.receipt_date">{{ rec.dateLabel }}</time>
                  <span>{{ rec.received ? '实收 ' + rec.received : '查看明细' }} <VanIcon name="arrow" aria-hidden="true" /></span>
                </summary>
                <div class="batch-detail">
                  <p class="rec-meta">{{ [rec.receipt_date, rec.receipt_number, rec.actor_name, rec.warehouse_name].filter(Boolean).join(' · ') }}</p>
                  <p v-for="(item, index) in rec.lines" :key="index" class="rec-line">
                    {{ item.part_name || '部位' }} · 实收 {{ displayQuantity(item.received_quantity) }} {{ item.unit }}<template v-if="item.quality_display"> · {{ item.quality_display }}</template><template v-if="item.zone_name">（{{ item.zone_name }}）</template>
                  </p>
                </div>
              </details>
            </li>
          </ol>
          <p v-else class="empty-records">{{ detail.receipt_records ? '暂无回货记录' : '此单未提供分批回货明细' }}</p>
        </section>

        <section v-if="detail.inputs?.length" class="paper-section">
          <h3>裁片发出</h3>
          <div v-for="piece in detail.inputs" :key="piece.component_identity" class="piece-row">
            <div>
              <strong>{{ piece.part_name }}</strong>
              <small>{{ piece.factory_name }}<template v-if="piece.factory_name"> · </template>应发 {{ displayQuantity(piece.target_quantity) }} {{ piece.unit }}</small>
            </div>
            <span><span class="sr-only">已发 </span>{{ displayQuantity(piece.dispatched_quantity) }} {{ piece.unit }}</span>
          </div>
        </section>

        <details v-if="sharedMaterialRecords.length" :key="'materials-' + detail.id" class="paper-fold shared-materials">
          <summary>整单辅料发出记录 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <div v-for="record in sharedMaterialRecords" :key="record.id" class="record-row">
            <p class="rec-meta">{{ record.business_date }} · {{ record.record_number }}</p>
            <p v-for="material in record.materials" :key="material.id" class="rec-line">
              {{ material.name }} · {{ displayQuantity(material.quantity) }} {{ material.unit }} → {{ material.factory_name }}
            </p>
          </div>
        </details>

        <details v-if="visibleLines.length" :key="'lines-' + detail.id" class="paper-fold"
          :open="!isSewing || route.query.focus !== 'receipts'">
          <summary>部位 / 裁片进度 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <div v-for="line in visibleLines" :key="line.id" class="record-row line-progress-row">
            <div class="line-head"><strong>{{ line.part_name }}</strong><small>{{ line.factory_name }}</small></div>
            <div class="line-stats">
              <span>计划 {{ displayQuantity(line.quantity) }} {{ line.unit }}</span>
              <span v-if="!detail.inputs?.length && line.dispatched_quantity !== undefined">已发 {{ displayQuantity(line.dispatched_quantity) }} {{ line.unit }}</span>
              <span v-if="Number(line.transferred_quantity) > 0">已直拉车缝 {{ displayQuantity(line.transferred_quantity) }} {{ line.unit }}</span>
              <span v-if="!detail.inputs?.length && line.receivable_quantity !== undefined">{{ detail.screen_print_pieces ? '待交' : '待回' }} {{ displayQuantity(line.receivable_quantity) }} {{ line.unit }}</span>
              <span v-if="line.received_quantity !== undefined">已回 {{ displayQuantity(line.received_quantity) }} {{ line.unit }}</span>
            </div>
          </div>
        </details>

        <details v-if="detail.internal_sewing_parts?.length" class="paper-fold">
          <summary>本厂车缝部位 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <div v-for="part in detail.internal_sewing_parts" :key="part.component_identity" class="record-row">
            {{ part.part_name }} · {{ displayQuantity(part.quantity) }} {{ part.unit }}
          </div>
        </details>

        <details v-if="detail.transferred_records?.length" class="paper-fold">
          <summary>丝印直拉车缝记录 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <div v-for="rec in detail.transferred_records" :key="rec.id" class="record-row">
            <p class="rec-meta">{{ rec.actual_dispatch_date }} · {{ rec.actor_name }} · 去向单 {{ rec.sewing_plan_number }}</p>
            <p v-for="(item, idx) in rec.lines" :key="idx" class="rec-line">
              {{ item.part_name }} · {{ displayQuantity(item.quantity) }} {{ item.unit }}（{{ item.source_factory_name }} → {{ item.factory_name }}）
            </p>
          </div>
        </details>

        <details v-if="detail.dispatch_records?.length" class="paper-fold">
          <summary>发料记录 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <div v-for="rec in detail.dispatch_records" :key="rec.id" class="record-row">
            <p class="rec-meta">{{ rec.actual_dispatch_date }} · {{ rec.actor_name }} · {{ rec.order_number }}</p>
            <p v-for="(item, idx) in rec.lines" :key="idx" class="rec-line">
              {{ item.part_name || '裁片' }} · {{ displayQuantity(item.quantity) }} {{ item.unit }} → {{ item.factory_name }}
            </p>
          </div>
        </details>

        <details class="paper-fold">
          <summary>单据信息 <VanIcon name="arrow" aria-hidden="true" /></summary>
          <dl class="order-info">
            <div><dt>外发单号</dt><dd>{{ detail.order_number }}</dd></div>
            <div><dt>工艺类别</dt><dd>{{ detail.craft_name }}</dd></div>
            <div><dt>计划外发</dt><dd>{{ detail.planned_dispatch_date || '—' }}</dd></div>
            <div><dt>预计回货</dt><dd>{{ detail.expected_return_date || '—' }}</dd></div>
            <div v-if="detail.remark"><dt>外发备注</dt><dd>{{ detail.remark }}</dd></div>
          </dl>
        </details>
      </template>
    </main>

    <footer v-if="canShowPickup && detail" class="pickup-footer">
      <VanButton block type="primary" @click="pickupOpen = true">
        {{ pendingPickup ? '核对上次拉货' : '登记拉货（拉去车缝厂）' }}
      </VanButton>
    </footer>
    <PrintingPickupDrawer v-if="canShowPickup && detail" v-model:show="pickupOpen" :print-order="detail" @submitted="pickupSubmitted" />
  </div>
</template>

<style scoped>
.outsourcing-detail { min-width: 0; background: white; color: #101f3e; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.detail-header { padding: calc(9px + env(safe-area-inset-top)) 20px 16px; background: linear-gradient(110deg, #edf5ff, #dcecff); }
.return-link { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; border: 0; background: none; padding: 0; color: inherit; font-size: 16px; }
.return-link i { font-size: 20px; }
.detail-header h1 { margin: 8px 0 0; font-size: 32px; font-weight: 750; line-height: 1.2; letter-spacing: -.04em; }
.detail-body { padding: 18px 20px max(32px, env(safe-area-inset-bottom)); }
.detail-task-head h2 { margin: 0; font-size: 27px; font-weight: 750; line-height: 1.25; letter-spacing: -.02em; }
.detail-task-head p { margin: 4px 0 0; font-size: 17px; color: #44516a; }
.member-picker { margin-top: 18px; }
.detail-body h3 { margin: 0; font-size: 20px; font-weight: 700; line-height: 1.35; }
.receipts { margin-top: 25px; }
.receipt-total { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; padding: 10px 14px; margin-bottom: 20px; border-radius: 9px; background: #ecf4ff; font-size: 20px; font-weight: 650; }
.receipt-total strong { font-size: 26px; }
.receipt-timeline { list-style: none; padding: 0; margin: 8px 0 0; }
.receipt-timeline li { position: relative; padding-left: 26px; }
.receipt-timeline li::before { content: ''; z-index: 1; position: absolute; top: 19px; left: 3px; width: 9px; height: 9px; border: 2px solid #91a1b8; border-radius: 50%; background: white; box-sizing: border-box; }
.receipt-timeline li:not(:last-child)::after { content: ''; position: absolute; inset: 23px auto -20px 7px; width: 1px; background: #c8d2df; }
summary { cursor: pointer; list-style: none; }
summary::-webkit-details-marker { display: none; }
.receipt-timeline summary, .paper-fold summary, .piece-row, .line-head, .order-info div { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.receipt-timeline li + li details { border-top: 1px solid #e2e8ef; }
.receipt-timeline summary { min-height: 48px; font-size: 16px; }
.receipt-timeline summary span, .piece-row > span { text-align: right; }
.receipt-timeline summary i { font-size: 12px; color: #748198; }
details[open] > summary > i, details[open] > summary span i { transform: rotate(90deg); }
summary:focus-visible { outline: 2px solid #176bea; outline-offset: 2px; }
.batch-detail { padding-bottom: 10px; }
.empty-records, small, .rec-meta, .line-stats, .order-info dt { color: #58677d; }
.empty-records { margin: 10px 0; font-size: 15px; }
.paper-section { margin-top: 10px; padding-top: 14px; border-top: 1px solid #dee5ef; }
.piece-row { min-height: 52px; padding-block: 7px; font-size: 17px; }
.piece-row + .piece-row { border-top: 1px solid #e2e8ef; }
.piece-row strong { font-weight: 550; }
.piece-row small { display: block; font-size: 13px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.paper-fold { margin-top: 10px; }
.paper-fold summary { min-height: 44px; padding: 9px 12px; border-radius: 8px; background: #f3f6fa; font-weight: 600; }
.paper-fold summary i { font-size: 14px; color: #54718f; }
.shared-materials summary { color: #1264d8; background: #eff5ff; }
.rec-meta, .line-stats, .rec-line { margin: 0; font-size: 14px; }
.line-stats { display: flex; flex-wrap: wrap; gap: 3px 12px; }
.rec-line, .line-stats { margin-top: 4px; }
.order-info { margin: 12px 0; }
.order-info div { padding: 4px 0; }
.order-info dt { flex: none; }
.order-info dd { margin: 0; text-align: right; }
.detail-loading { padding: 48px 0; text-align: center; }
.pickup-footer { position: sticky; bottom: 0; padding: 10px 20px max(12px, env(safe-area-inset-bottom)); background: white; border-top: 1px solid #e2e8ef; }
.pickup-notice { padding: 11px 14px; border-radius: 8px; background: #eff5ff; }
</style>
