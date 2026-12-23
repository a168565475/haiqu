<script setup lang="ts">
import type { DirectoryAccount, DirectoryResponse, DirectorySettlement } from '@/types/financeLedgerDirectory';
import AmountCell from './amount-cell.vue';
import {
  differentAmounts,
  metrics,
  money,
  monthKey,
  months,
  originalAmount,
  paymentMonths,
  years
} from './directory-amounts';
import SheetFrame from './sheet-frame.vue';
import type { AccountScope } from './use-ledger-directory';

/** 旧账目录：每家单位一行，三年货款、开票、实付、余额，2026 年各月货款和付款栏 */
defineProps<{ catalog: DirectoryResponse }>();
const emit = defineEmits<{ open: [code: string, scope?: AccountScope] }>();

const accountHeadings = ['类别', '物料名称', '结账周期', '备注'];
const settlementHeadings = ['申请金额', '原付款栏', '计划未付', '实际已付', '备注'];
const settlementAmounts: Array<'requested' | 'source_paid' | 'planned'> = ['requested', 'source_paid', 'planned'];
const settlementOf = (row: DirectoryAccount, month: string): DirectorySettlement => row.settlements[monthKey(month)];
const invoicedElsewhere = (row: DirectoryAccount, year: string) =>
  differentAmounts(row.years[year].dated_invoiced, row.years[year].invoiced);
</script>

<template>
  <SheetFrame label="可滚动的原表目录">
    <table aria-label="供应商往来目录">
      <thead>
        <tr>
          <th rowspan="2" scope="col" class="is-fixed">往来单位</th>
          <th v-for="heading in accountHeadings" :key="heading" rowspan="2" scope="col">{{ heading }}</th>
          <th v-for="year in years" :key="year" colspan="4" scope="colgroup">{{ year }} 年</th>
          <th colspan="12" scope="colgroup">2026 年各月货款</th>
          <th rowspan="2" scope="col">应付账款</th>
          <th v-for="month in paymentMonths" :key="month" colspan="5" scope="colgroup">
            {{ Number(month) }} 月付款记录
          </th>
        </tr>
        <tr>
          <template v-for="year in years" :key="year">
            <th v-for="metric in metrics" :key="metric.key" scope="col">{{ metric.label }}</th>
          </template>
          <th v-for="month in months" :key="month" scope="col">{{ Number(month) }} 月</th>
          <template v-for="month in paymentMonths" :key="month">
            <th v-for="heading in settlementHeadings" :key="heading" scope="col">{{ heading }}</th>
          </template>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in catalog.data" :key="row.code">
          <th scope="row" class="is-fixed">
            <button type="button" :title="row.name" @click="emit('open', row.code)">{{ row.name }}</button>
          </th>
          <td>{{ row.category || '—' }}</td>
          <td>{{ row.material || '—' }}</td>
          <td>{{ row.terms || '—' }}</td>
          <td class="is-note">{{ row.note || '—' }}</td>
          <template v-for="year in years" :key="year">
            <td v-for="metric in metrics" :key="metric.key" class="is-money">
              <AmountCell
                :value="row.years[year][metric.key]"
                :title="`${year} 年${metric.label}`"
                @open="emit('open', row.code, { year, kind: metric.kind })"
              />
              <small v-if="metric.key === 'invoiced' && invoicedElsewhere(row, year)">
                <button type="button" @click="emit('open', row.code, { year, kind: 'invoice' })">
                  按开票日期 {{ money(row.years[year].dated_invoiced) }}
                </button>
              </small>
              <small v-if="originalAmount(row.years[year], metric) !== null">
                原表 {{ money(originalAmount(row.years[year], metric)) }}
              </small>
            </td>
          </template>
          <td v-for="month in months" :key="month" class="is-money">
            <AmountCell
              :value="row.months[monthKey(month)]"
              :title="`2026 年 ${Number(month)} 月货款`"
              @open="emit('open', row.code, { year: '2026', month, kind: 'goods' })"
            />
          </td>
          <td class="is-money"><AmountCell :value="row.payable" @open="emit('open', row.code)" /></td>
          <template v-for="month in paymentMonths" :key="month">
            <td v-for="key in settlementAmounts" :key="key" class="is-money">
              {{ money(settlementOf(row, month)[key]) }}
            </td>
            <td class="is-money">
              <AmountCell
                :value="settlementOf(row, month).paid"
                :title="`${Number(month)} 月实付明细`"
                @open="emit('open', row.code, { year: '2026', month, kind: 'payment', settlement: month })"
              />
            </td>
            <td class="is-note">{{ settlementOf(row, month).note || '—' }}</td>
          </template>
        </tr>
      </tbody>
      <tfoot>
        <tr>
          <th scope="row" class="is-fixed">合计</th>
          <td colspan="28"></td>
          <td class="is-money">{{ money(catalog.meta.totals.payable) }}</td>
          <template v-for="month in paymentMonths" :key="month">
            <td v-for="key in settlementAmounts" :key="key" class="is-money">
              {{ money(catalog.meta.totals.settlements[monthKey(month)][key]) }}
            </td>
            <td class="is-money">{{ money(catalog.meta.totals.settlements[monthKey(month)].paid) }}</td>
            <td></td>
          </template>
        </tr>
      </tfoot>
    </table>
    <p v-if="!catalog.data.length" class="py-40px text-center text-secondary">暂无目录记录</p>
  </SheetFrame>
  <footer class="h-56px flex-y-center shrink-0 justify-between px-20px">
    <span class="text-secondary">共 {{ catalog.meta.total }} 条目录记录</span>
    <strong class="font-600 tabular-nums">应付账款合计 {{ money(catalog.meta.totals.payable) }} 元</strong>
  </footer>
</template>
