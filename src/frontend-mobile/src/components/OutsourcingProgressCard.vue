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
const printPieces = computed(() => !props.sewing && props.row.plan_summary?.receivable_quantity !== undefined)
const deadline = computed(() => {
  if (!props.row.delivery_date) return ''
  const [, month, day] = props.row.delivery_date.split('-')
  return `${Number(month)}月${Number(day)}日`
})

function planQuantity(field: 'planned_quantity' | 'transferred_quantity' | 'receivable_quantity') {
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
        <table class="color-table">
          <thead><tr><th scope="col">颜色 / 色号</th><th scope="col">裁片已发</th><th scope="col">{{ sewing ? '车缝已回' : '丝印待交' }}</th></tr></thead>
          <tbody>
            <tr v-for="member in members" :key="member.id">
              <th scope="row"><span v-if="productNames.length > 1">{{ member.product_name }} · </span>{{ member.product_color_display || '—' }}</th>
              <td><OutsourcingCardQuantity :items="member.dispatched_quantities" /></td><td><OutsourcingCardQuantity :items="sewing ? member.returned_quantities : member.receivable_quantities" /></td>
            </tr>
          </tbody>
        </table>
      </template>
      <template v-else>
        <div class="product-heading"><h3>{{ [row.product?.product_name, displayProductColor(row.product?.color_name)].filter(Boolean).join(' · ') || '未命名产品' }}</h3></div>
        <dl v-if="printPieces" class="print-amounts">
          <div><dt>待交裁片</dt><dd><OutsourcingCardQuantity :items="planQuantity('receivable_quantity')" /></dd></div>
          <div><dt>已直拉车缝</dt><dd><OutsourcingCardQuantity :items="planQuantity('transferred_quantity')" /></dd></div>
        </dl>
        <dl v-else class="simple-amounts">
          <div><dt>{{ sewing && row.is_plan ? '裁片已发' : '已发出' }}</dt><dd><OutsourcingCardQuantity :items="row.dispatched_quantities" /></dd></div>
          <div><dt>{{ sewing ? '车缝已回' : '已回货' }}</dt><dd><OutsourcingCardQuantity :items="row.returned_quantities" /></dd></div>
        </dl>
        <p v-if="!sewing && deadline" class="delivery">预计 {{ deadline }}交货</p>
      </template>
    </div>
    <details class="order-info">
      <summary>外发单 {{ row.order_number }}</summary>
      <dl class="record-metrics">
        <div v-if="row.plan_summary?.planned_quantity !== undefined || row.plan_summary?.quantity_totals?.length">
          <dt>计划</dt><dd><OutsourcingCardQuantity :items="planQuantity('planned_quantity')" /></dd>
        </div>
        <div><dt>已发出</dt><dd><OutsourcingCardQuantity :items="row.dispatched_quantities" /></dd></div>
        <div><dt>已回货</dt><dd><OutsourcingCardQuantity :items="row.returned_quantities" /></dd></div>
        <div v-for="member in members.filter(item => item.planned_quantities)" :key="member.id">
          <dt>{{ productNames.length > 1 ? member.product_name + ' · ' : '' }}{{ member.product_color_display }}计划</dt>
          <dd><OutsourcingCardQuantity :items="member.planned_quantities" /></dd>
        </div>
      </dl>
    </details>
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
.color-table { width: 100%; border-collapse: separate; border-spacing: 0; table-layout: fixed; font-size: 15px; }
.color-table th, .color-table td { padding: 7px 5px; text-align: right; font-weight: 500; }
.color-table thead th { background: #f0f4f9; color: #46566b; font-size: 13px; }
.color-table th:first-child { width: 46%; text-align: left; }
.color-table thead th:first-child { border-radius: 5px 0 0 5px; }
.color-table thead th:last-child { border-radius: 0 5px 5px 0; }
.color-table tbody :is(th,td) { border-bottom: 1px solid #e8edf3; }
.print-amounts, .simple-amounts { margin: 0; display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); }
.print-amounts { overflow: hidden; background: #eff6ff; border-radius: 8px; text-align: center; }
.print-amounts dt { padding: 5px; background: #e0eeff; font-size: 14px; }
.print-amounts dd { margin: 0; padding: 4px; font-size: 24px; font-weight: 680; }
.print-amounts > div + div { border-inline-start: 1px solid #cfdef0; }
.simple-amounts { column-gap: 12px; }
.simple-amounts dt { color: #546376; font-size: 13px; }
.simple-amounts dd { margin: 0; font-weight: 620; }
.delivery { margin-top: 8px; }
.order-info { position: relative; width: fit-content; max-width: 100%; color: #57677b; font-size: 12px; }
.order-info summary { cursor: pointer; padding: 5px 0; }
.order-info[open] { width: 100%; }
.record-metrics { margin: 0 0 5px; padding: 7px 10px; background: #f6f8fb; border-radius: 6px; }
.record-metrics div { display: flex; justify-content: space-between; gap: 8px; }
.record-metrics dd { margin: 0; color: var(--ink); }
.pickup-entry-btn, .receipts-link { position: relative; width: 100%; min-height: 44px; display: flex; align-items: center; justify-content: center; gap: 5px; border: none; font-size: 16px; font-weight: 600; }
.pickup-entry-btn { border-radius: 8px; background: #176bf0; color: white; }
.receipts-link { background: white; color: var(--accent); border-top: 1px solid var(--line); }
</style>
