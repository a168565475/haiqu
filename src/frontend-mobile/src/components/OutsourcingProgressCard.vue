<script setup lang="ts">
import { computed } from 'vue'
import { Icon as VanIcon } from 'vant'
import 'vant/es/icon/style'
import type { MobileOutsourcingRow } from '@/types/outsourcingMobile'
import { displayProductColor } from '@/utils/planDisplay'
import OutsourcingCardQuantity from './OutsourcingCardQuantity.vue'

const props = defineProps<{ row: MobileOutsourcingRow; sewing: boolean; canPickup: boolean }>()
const emit = defineEmits<{ open: [section?: 'pickup' | 'receipts'] }>()

const members = computed(() => props.row.sewing_products ?? [])
const productNames = computed(() => [...new Set(members.value.map(member => member.product_name).filter(Boolean))])
const productName = computed(() => productNames.value.length === 1 ? productNames.value[0] : '产品明细')
const colorCount = computed(() => new Set(members.value.map(member => member.product_color_display).filter(Boolean)).size)
const colors = computed(() => members.value.map(member => (
  (productNames.value.length > 1 ? member.product_name + ' · ' : '') + (member.product_color_display || '—')
)).join('、'))
const progress = computed(() => [
  { label: '外发进度', value: props.row.dispatch_required === false ? null : planProgress('dispatch_progress'),
    empty: props.row.dispatch_required === false ? '无需外发' : '—' },
  { label: '入库进度', value: planProgress('receipt_progress'), empty: '—' },
])
const planned = computed(() => planQuantity('planned_quantity'))
const pending = computed(() => !props.sewing && !members.value.length ? planQuantity('receivable_quantity') : undefined)
const hasDetails = computed(() => planned.value?.length || pending.value?.length ||
  members.value.some(member => member.planned_quantities || (!props.sewing && member.receivable_quantities)))
const deadline = computed(() => {
  if (!props.row.delivery_date) return ''
  const [, month, day] = props.row.delivery_date.split('-')
  return `${Number(month)}月${Number(day)}日`
})

// 车缝按裁片发出、按部位入库，两项都使用服务端的整单进度。
function planProgress(field: 'dispatch_progress' | 'receipt_progress') {
  const value = props.row.is_plan ? props.row.plan_summary?.[field] : null
  if (value == null || String(value).trim() === '') return null
  const percent = Number(value)
  return Number.isFinite(percent) ? Math.round(Math.min(100, Math.max(0, percent)) * 10) / 10 : null
}

function planQuantity(field: 'planned_quantity' | 'receivable_quantity') {
  const summary = props.row.plan_summary
  if (summary?.quantity_totals?.length) {
    return summary.quantity_totals.flatMap(total => (
      total[field] === undefined ? [] : [{quantity: total[field], unit: total.unit}]
    ))
  }
  const value = summary?.[field]
  return value === undefined ? undefined : [{quantity: value, unit: ''}]
}
</script>

<template>
  <article class="order-slip" :data-task-number="row.production_task_number">
    <div class="card-main">
      <div class="slip-head">
        <h2><button class="task-number" type="button" :aria-label="`查看外发单 ${row.order_number} 详情`" @click="emit('open')">
          {{ row.production_task_number || row.order_number }}
        </button></h2>
        <span class="order-state" :class="{cancelled: row.status === 'CANCELLED'}">{{ row.status_display }}</span>
      </div>
      <p class="partner">{{ row.factory_names.join('、') || '待定加工厂' }}<template v-if="sewing && deadline">
        <span class="meta-dot"> · </span>预计 {{ deadline }}回货</template></p>

      <template v-if="members.length">
        <div class="product-heading"><h3>{{ productName }}</h3><span v-if="colorCount">{{ colorCount }} 个颜色</span></div>
        <p class="member-colors">{{ colors }}</p>
      </template>
      <div v-else class="product-heading"><h3>{{ [row.product?.product_name, displayProductColor(row.product?.color_name)].filter(Boolean).join(' · ') || '未命名产品' }}</h3></div>
      <dl class="progress-pair">
        <div v-for="item in progress" :key="item.label">
          <dt>{{ item.label }}</dt>
          <dd v-if="item.value !== null" class="progress-pill" role="progressbar"
            :aria-label="item.label" :aria-valuenow="item.value" :style="{ '--progress': item.value + '%' }"
            :data-percent="item.value + '%'">{{ item.value }}%</dd>
          <dd v-else class="progress-pill">{{ item.empty }}</dd>
        </div>
      </dl>
      <p v-if="!sewing && !members.length && deadline" class="delivery">预计 {{ deadline }}交货</p>
    </div>
    <details v-if="hasDetails" class="order-info">
      <summary>外发单 {{ row.order_number }}</summary>
      <dl class="record-metrics">
        <div v-if="planned?.length"><dt>计划</dt><dd><OutsourcingCardQuantity :items="planned" /></dd></div>
        <div v-if="pending?.length"><dt>待交裁片</dt><dd><OutsourcingCardQuantity :items="pending" /></dd></div>
        <template v-for="member in members" :key="member.id">
          <div v-if="member.planned_quantities">
            <dt>{{ productNames.length > 1 ? member.product_name + ' · ' : '' }}{{ member.product_color_display }}计划</dt>
            <dd><OutsourcingCardQuantity :items="member.planned_quantities" /></dd>
          </div>
          <div v-if="!sewing && member.receivable_quantities">
            <dt>{{ productNames.length > 1 ? member.product_name + ' · ' : '' }}{{ member.product_color_display }}待交</dt>
            <dd><OutsourcingCardQuantity :items="member.receivable_quantities" /></dd>
          </div>
        </template>
      </dl>
    </details>
    <p v-else class="order-info">外发单 {{ row.order_number }}</p>
    <button v-if="sewing" type="button" class="receipts-link" @click="emit('open', 'receipts')">
      查看回货记录 <VanIcon name="arrow" aria-hidden="true" />
    </button>
    <button v-if="canPickup" type="button" class="pickup-entry-btn" @click="emit('open', 'pickup')">
      登记拉货 <VanIcon name="arrow" aria-hidden="true" />
    </button>
  </article>
</template>

<style scoped>
.order-slip {
  position: relative;
  margin: 0 0 12px;
  padding: 14px 15px 10px;
  background: #fff;
  border: 1px solid #e1e8ef;
  border-radius: 13px;
  box-shadow: 0 2px 6px #2a538409;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.slip-head, .product-heading { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
.slip-head h2, .product-heading h3 { margin: 0; }
.slip-head h2 { min-width: 0; line-height: 1.22; }
.task-number { padding: 3px 0; border: 0; background: none; text-align: left; color: var(--ink); font-weight: 720; letter-spacing: -.025em; font-size: 23px; overflow-wrap: anywhere; }
.task-number::after { content: ''; position: absolute; inset: 0; border-radius: 13px; }
.task-number:focus-visible::after { outline: 2px solid var(--accent); outline-offset: -2px; }
.order-state { flex-shrink: 0; max-width: 35%; padding: 2px 7px; color: #145bb5; background: #eef5fe; border-radius: 6px; font-size: 13px; font-weight: 550; }
.order-state.cancelled { background: #f1f3f5; color: #586374; }
.partner, .delivery { margin: 4px 0 0; color: #475569; font-size: 14px; line-height: 1.55; }
.meta-dot { margin: 0 3px; }
.product-heading { margin: 10px 0; padding-top: 9px; border-top: 1px solid var(--line); }
.product-heading h3 { font-size: 17px; line-height: 1.4; }
.product-heading > span { flex-shrink: 0; font-size: 13px; color: #546376; }
.member-colors { margin: -6px 0 10px; font-size: 14px; color: #475569; }
.progress-pair { margin: 0 0 5px; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.progress-pair dt { margin-bottom: 5px; color: #475569; font-size: 13px; }
.progress-pill, .progress-pill::after { display: grid; place-items: center; }
.progress-pill {
  position: relative;
  pointer-events: none;
  overflow: hidden;
  margin: 0;
  min-height: 24px;
  border-radius: 999px;
  background: #e7f0ff;
  color: #164993;
  font-size: 14px;
  font-weight: 650;
}
/* 同一位置叠一层白字，随实色一起裁切，半满时两边数字都能看清。 */
.progress-pill[data-percent]::after {
  content: attr(data-percent);
  position: absolute;
  inset: 0;
  background: var(--accent);
  color: white;
  clip-path: inset(0 calc(100% - var(--progress)) 0 0);
}
.delivery { margin-top: 8px; }
.order-info { position: relative; width: fit-content; max-width: 100%; color: #57677b; font-size: 12px; }
p.order-info { margin: 5px 0; }
.order-info summary { cursor: pointer; padding: 5px 0; }
.order-info[open] { width: 100%; }
.record-metrics { margin: 0 0 5px; padding: 7px 10px; background: #f6f8fb; border-radius: 6px; }
.record-metrics div { display: flex; justify-content: space-between; gap: 8px; }
.record-metrics dd { margin: 0; color: var(--ink); }
.pickup-entry-btn, .receipts-link { position: relative; width: 100%; min-height: 44px; display: flex; align-items: center; justify-content: center; gap: 5px; border: none; font-size: 16px; font-weight: 600; }
.pickup-entry-btn { border-radius: 8px; background: #176bf0; color: white; }
.receipts-link { background: white; color: var(--accent); border-top: 1px solid var(--line); }
</style>
