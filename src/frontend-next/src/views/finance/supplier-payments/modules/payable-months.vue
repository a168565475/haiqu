<script setup lang="ts">
import { ArrowDown, ArrowRight } from '@element-plus/icons-vue';
import type { ApplicationPayableMonth } from '@/types/financeSupplierPayments';
import { ledgerMoney, moneyFromCents, payableKindLabels } from '../../supplierLedgerDisplay';
import { selectable } from '../use-application-form';
import type { ApplicationFormState } from '../use-application-form';

/** 按货款月选款：勾月份选中整月，展开后可逐张勾选并改本次申请金额 */
const props = defineProps<{ state: ApplicationFormState }>();
const {
  isFactory,
  months,
  expanded,
  amounts,
  loading,
  chosen,
  monthTotal,
  clearError,
  selectPayable,
  selectMonth,
  toggleMonth
} = props.state;

const anyChosen = (month: ApplicationPayableMonth) => month.payables.some(item => chosen(item.id));
const monthSelectable = (month: ApplicationPayableMonth) => month.requestable_amount !== '0.00';
const allChosen = (month: ApplicationPayableMonth) =>
  monthSelectable(month) && month.payables.filter(selectable).every(item => chosen(item.id));
</script>

<template>
  <div class="month-frame">
    <table class="month-table" aria-label="货款月份">
      <thead>
        <tr>
          <th scope="col" class="is-check" aria-label="勾选"></th>
          <th scope="col">货款月份</th>
          <th scope="col" class="is-num">当前未抵金额</th>
          <th scope="col" class="is-num">其他申请已占用金额</th>
          <th scope="col" class="is-num">本次可申请金额</th>
          <th scope="col" class="is-num">本次申请金额</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="month in months" :key="month.month">
          <tr class="month-row" :class="{ 'is-selected': anyChosen(month) }">
            <td class="is-check">
              <ElCheckbox
                :model-value="allChosen(month)"
                :indeterminate="anyChosen(month) && !allChosen(month)"
                :disabled="!monthSelectable(month)"
                :aria-label="`勾选 ${month.month}`"
                @change="selectMonth(month, Boolean($event))"
              />
            </td>
            <td>
              <button
                type="button"
                class="month-toggle"
                :aria-expanded="expanded.includes(month.month)"
                @click="toggleMonth(month.month)"
              >
                <ElIcon>
                  <ArrowDown v-if="expanded.includes(month.month)" />
                  <ArrowRight v-else />
                </ElIcon>
                {{ month.month }}
              </button>
            </td>
            <td class="is-num">{{ ledgerMoney(month.current_balance) }}</td>
            <td class="is-num">{{ ledgerMoney(month.occupied_amount) }}</td>
            <td class="is-num">{{ ledgerMoney(month.requestable_amount) }}</td>
            <td class="is-num">{{ moneyFromCents(monthTotal(month)) }}</td>
          </tr>
          <tr v-if="expanded.includes(month.month)">
            <td colspan="6" class="source-cell">
              <table :aria-label="`${month.month}${isFactory ? ' 外发应付明细' : ' 采购应付明细'}`">
                <thead>
                  <tr>
                    <th scope="col" class="is-check" aria-label="勾选"></th>
                    <th scope="col">{{ isFactory ? '外发应付单号' : '采购应付单号' }}</th>
                    <th scope="col">{{ isFactory ? '业务日期' : '入库日期' }}</th>
                    <th scope="col" class="is-num">已确认应付金额</th>
                    <th scope="col">账期月数</th>
                    <th scope="col">到期月份</th>
                    <th scope="col" class="is-num">已抵金额</th>
                    <th scope="col" class="is-num">尚未抵账金额</th>
                    <th scope="col" class="is-num">本次可申请金额</th>
                    <th scope="col">本次申请金额</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in month.payables" :key="item.id" :class="{ 'is-selected': chosen(item.id) }">
                    <td class="is-check">
                      <ElCheckbox
                        :model-value="chosen(item.id)"
                        :disabled="!selectable(item)"
                        :aria-label="`勾选 ${item.number}`"
                        @change="selectPayable(item, Boolean($event))"
                      />
                    </td>
                    <td :title="item.number">
                      <span class="mr-8px text-12px text-secondary">
                        {{ payableKindLabels[item.payable_kind] || item.payable_kind }}
                      </span>
                      {{ item.number }}
                    </td>
                    <td>{{ item.inbound_date }}</td>
                    <td class="is-num">{{ ledgerMoney(item.confirmed_amount) }}</td>
                    <td>{{ item.payment_term_months ? `${item.payment_term_months} 个月` : '待确认' }}</td>
                    <td>{{ item.due_month ?? '—' }}</td>
                    <td class="is-num">{{ ledgerMoney(item.offset_amount) }}</td>
                    <td class="is-num">{{ ledgerMoney(item.current_balance) }}</td>
                    <td class="is-num">{{ ledgerMoney(item.requestable_amount) }}</td>
                    <td>
                      <ElInput
                        v-model="amounts[item.id]"
                        class="!w-112px"
                        inputmode="decimal"
                        :disabled="!chosen(item.id)"
                        placeholder="0.00"
                        :aria-label="`${item.number} 本次申请金额`"
                        @input="clearError"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </td>
          </tr>
        </template>
        <tr v-if="!loading && !months.length">
          <td class="py-24px text-center text-secondary" colspan="6">该往来单位暂无可申请应付</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped lang="scss">
.month-frame {
  overflow: auto;
  max-height: 460px;
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
}

table {
  width: 100%;
  border-collapse: collapse;
  white-space: nowrap;
}

th,
td {
  height: 42px;
  padding: 0 10px;
  border-bottom: 1px solid var(--erp-color-border);
  text-align: left;

  &.is-num {
    font-variant-numeric: tabular-nums;
    text-align: right;
  }

  &.is-check {
    width: 48px;
    text-align: center;
  }
}

th {
  background: var(--erp-color-surface-subtle);
  font-weight: 500;
}

.month-table > thead {
  position: sticky;
  z-index: 1;
  top: 0;
}

.is-selected > td {
  background: var(--erp-color-selected);
}

.source-cell {
  height: auto;
  padding: 0 0 0 24px;
}

.month-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;

  &:hover {
    color: var(--erp-color-selected-text);
  }
}
</style>
