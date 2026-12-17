<script setup lang="ts">
import { computed } from 'vue'
import ProductListSummary from '@/components/common/ProductListSummary.vue'
import type { OutboundLine } from '@/types/outboundDocument'
import { formatScheduleQuantity } from '@/utils/scheduleExecution'

const props = defineProps<{ lines: OutboundLine[]; trace?: boolean }>()
const first = computed(() => props.lines[0])
const movements = computed(() => first.value?.movements ?? [])
const numbers = computed(() => [...new Set(movements.value.map(row => row.number).filter(Boolean))])
const balances = computed(() => movements.value.some(row => row.before_quantity != null))
const hasProductColor = computed(() => props.lines.some(line => line.product_color))
const hasSpray = computed(() => props.lines.some(line => line.spray_color))
</script>

<template>
  <ElTooltip v-if="first" :trigger="['hover', 'focus']" :show-after="250" placement="bottom"
    popper-class="product-details-popper">
    <template #content>
      <div class="outbound-preview">
        <table v-if="trace" aria-label="原单扣库明细">
          <thead><tr>
            <th>原单号</th><th>产品</th><th>产品颜色</th>
            <th v-if="balances" class="amount">出库前库存</th><th class="amount">本次出库</th>
            <th v-if="balances" class="amount">出库后库存</th><th>经手人</th>
          </tr></thead>
          <tbody><tr v-for="(row, i) in movements" :key="i">
            <td>{{ row.number || '—' }}</td><td>{{ row.product || '—' }}</td><td>{{ row.product_color || '—' }}</td>
            <td v-if="balances" class="amount">{{ formatScheduleQuantity(row.before_quantity) }}</td>
            <td class="amount">{{ formatScheduleQuantity(row.quantity, first.unit) }}</td>
            <td v-if="balances" class="amount">{{ formatScheduleQuantity(row.after_quantity) }}</td><td>{{ row.actor }}</td>
          </tr></tbody>
        </table>
        <table v-else aria-label="出库明细">
          <thead><tr>
            <th>{{ first.kind ? '部位 / 裁片' : '品名' }}</th><th v-if="hasProductColor">产品颜色</th>
            <th>规格</th><th>{{ hasProductColor ? '实物颜色' : '颜色' }}</th><th v-if="hasSpray">喷塑颜色</th><th>仓库 / 库区</th><th class="amount">本次出库</th>
          </tr></thead>
          <tbody><tr v-for="(row, i) in lines" :key="i">
            <td>{{ row.item_name || '—' }}</td><td v-if="hasProductColor">{{ row.product_color || '—' }}</td>
            <td>{{ row.specification || '—' }}</td><td>{{ row.color || '—' }}</td>
            <td v-if="hasSpray">{{ row.spray_color || '—' }}</td>
            <td>{{ row.warehouse }} / {{ row.zone }}</td><td class="amount">{{ formatScheduleQuantity(row.quantity, row.unit) }}</td>
          </tr></tbody>
        </table>
      </div>
    </template>
    <ProductListSummary :label="(trace ? numbers[0] : first.item_name) || '—'"
      :count="trace ? numbers.length : lines.length" tabindex="0" />
  </ElTooltip>
</template>

<style scoped>
.outbound-preview { max-width: calc(100vw - 48px); max-height: min(420px, 50vh); overflow: auto; }
table { border-spacing: 0; font-size: 14px; line-height: 1.5; text-align: left; white-space: nowrap; }
th, td { padding: 3px 16px 3px 0; }
th:last-child, td:last-child { padding-right: 0; }
th { position: sticky; top: 0; background: var(--erp-tooltip-background); border-bottom: 1px solid var(--erp-tooltip-border); }
.amount { text-align: right; font-variant-numeric: tabular-nums; }
</style>
