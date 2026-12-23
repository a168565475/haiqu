<script setup lang="ts">
import { computed, ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ManualPayable } from '@/types/financeManualPayables';
import { moneyText } from '../../goodsAmounts';
import { ledgerMoney } from '../../supplierLedgerDisplay';
import { columns, lineAmount } from './manual-lines';
import { useManualEntry } from './use-manual-entry';
import type { PartyArchive } from './use-manual-entry';

/** 照着送货单手录应付：上面选单位和日期，下面像 Excel 一样填明细 */
const props = defineProps<{ defaultPartyType: PartyArchive; canConfirm: boolean }>();
const emit = defineEmits<{ close: []; saved: [record: ManualPayable] }>();

const entry = useManualEntry(props.defaultPartyType, record => emit('saved', record));
const {
  lines,
  filledLines,
  summary,
  addRows,
  navigate,
  pasteCells,
  partyType,
  party,
  date,
  number,
  note,
  options,
  loadingOptions,
  saving,
  error,
  retryInput,
  disabled,
  loadOptions,
  submit,
  pendingContent,
  confirmClose
} = entry;
useUnsavedChanges(pendingContent);

const partySelect = ref<SelectInstance>();
const partyOptions = computed(() => options.value[partyType.value]);
useGuidedFields(
  [{ select: () => partySelect.value, filled: () => Boolean(party.value) }],
  () => partyOptions.value.length > 0
);

async function close() {
  if (await confirmClose()) emit('close');
}
</script>

<template>
  <AppWindowDialog
    model-value
    title="财务手录应付"
    fullscreen
    edge-to-edge
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="close"
  >
    <div class="h-full min-h-0 flex-col gap-12px p-16px">
      <ElAlert v-if="error" type="error" :closable="false" :title="error" show-icon>
        <ElButton v-if="!partyOptions.length" link type="primary" @click="loadOptions">重读档案</ElButton>
      </ElAlert>
      <ElForm label-position="top" class="entry-head" :disabled="disabled" @submit.prevent>
        <ElFormItem label="类型">
          <ElRadioGroup v-model="partyType" aria-label="档案类型" @change="party = ''">
            <ElRadioButton value="suppliers">材料商</ElRadioButton>
            <ElRadioButton value="factories">加工厂</ElRadioButton>
          </ElRadioGroup>
        </ElFormItem>
        <ElFormItem label="往来单位" required>
          <ElSelect
            ref="partySelect"
            v-model="party"
            aria-label="往来单位"
            filterable
            clearable
            placeholder="输入名称搜索"
            :loading="loadingOptions"
          >
            <ElOption v-for="item in partyOptions" :key="item.id" :value="item.id" :label="item.name" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="收货日期" required>
          <ElDatePicker v-model="date" type="date" value-format="YYYY-MM-DD" aria-label="收货日期" />
        </ElFormItem>
        <ElFormItem label="送货单号">
          <ElInput v-model="number" aria-label="送货单号" placeholder="原单号（选填）" />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="note" aria-label="备注" placeholder="整单备注（选填）" />
        </ElFormItem>
      </ElForm>

      <div class="entry-scroll">
        <table :ref="entry.grid" class="entry-grid" aria-label="手录应付明细">
          <thead>
            <tr>
              <th scope="col" class="col-index">序号</th>
              <th
                v-for="col in columns"
                :key="col.key"
                scope="col"
                :class="[`col-${col.key}`, { 'is-num': col.numeric }]"
              >
                {{ col.label }}{{ col.key === 'unit_price' || col.key === 'amount' ? '（元）' : '' }}
                <span v-if="col.required" class="text-danger">*</span>
              </th>
              <th scope="col" class="col-operation">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(line, i) in lines" :key="i">
              <th scope="row" class="col-index">{{ i + 1 }}</th>
              <td
                v-for="(col, j) in columns"
                :key="col.key"
                @keydown="navigate($event, i, j)"
                @paste="pasteCells($event, i, j)"
              >
                <input
                  v-if="col.key === 'amount'"
                  class="is-num"
                  :class="{ 'is-manual': line.amount?.trim() }"
                  inputmode="decimal"
                  autocomplete="off"
                  aria-label="原单金额"
                  :title="line.amount?.trim() ? '手填金额优先，清空后恢复自动计算' : '按数量和单价自动计算，可手动修改'"
                  :disabled="disabled"
                  :value="line.amount ?? lineAmount(line)"
                  @input="line.amount = ($event.target as HTMLInputElement).value"
                  @blur="line.amount = line.amount?.trim() ? line.amount : null"
                />
                <input
                  v-else
                  v-model="line[col.key]"
                  :class="{ 'is-num': col.numeric }"
                  :aria-label="col.label"
                  :aria-required="col.required"
                  :inputmode="col.numeric ? 'decimal' : 'text'"
                  :placeholder="i === 0 ? col.placeholder : undefined"
                  :disabled="disabled"
                  autocomplete="off"
                />
              </td>
              <td class="col-operation">
                <ElButton
                  link
                  type="danger"
                  :aria-label="`删除第${i + 1}行`"
                  :disabled="disabled || lines.length === 1"
                  @click="lines.splice(i, 1)"
                >
                  删除
                </ElButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <template #footer>
      <div class="w-full flex-y-center flex-wrap gap-8px">
        <ElButton :disabled="disabled" @click="addRows(1)">加 1 行</ElButton>
        <ElButton :disabled="disabled" @click="addRows(5)">加 5 行</ElButton>
        <span class="text-secondary">可粘贴 Excel 多行数据；Tab 横移，回车换行</span>
        <div class="ml-auto mr-12px flex items-baseline gap-12px" aria-live="polite">
          <span class="text-secondary">已填 {{ filledLines.length }} 行</span>
          <span v-if="summary.pending" class="text-warning">{{ summary.pending }} 行待核价</span>
          <span class="text-secondary">{{ summary.pending ? '已填金额小计' : '合计金额' }}</span>
          <strong v-if="summary.cents !== null" class="text-16px font-600 tabular-nums">
            {{ ledgerMoney(moneyText(summary.cents)) }} 元
          </strong>
          <strong v-else class="text-danger font-600">请核对金额</strong>
        </div>
        <ElButton :disabled="saving" @click="close">关闭</ElButton>
        <ElButton :type="canConfirm && !retryInput ? undefined : 'primary'" :loading="saving" @click="submit(false)">
          {{ retryInput ? '按原内容重试' : '保存应付' }}
        </ElButton>
        <ElButton v-if="canConfirm && !retryInput" type="primary" :loading="saving" @click="submit(true)">
          保存并确认应付
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.entry-head {
  display: grid;
  flex: none;
  grid-template-columns: 170px minmax(200px, 280px) 160px minmax(140px, 200px) minmax(200px, 360px);
  gap: 0 16px;

  :deep(.el-form-item) {
    margin-bottom: 0;
  }

  :deep(.el-date-editor) {
    width: 100%;
  }

  @media (width <= 900px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 12px;
  }
}

.entry-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
}

.entry-grid {
  width: 100%;
  min-width: 980px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;

  th,
  td {
    height: 34px;
    padding: 0;
    border-right: 1px solid var(--erp-color-border);
    border-bottom: 1px solid var(--erp-color-border);
  }

  thead th {
    position: sticky;
    z-index: 1;
    top: 0;
    padding: 0 10px;
    background: var(--erp-color-surface-subtle);
    font-weight: 500;
    text-align: left;

    &.is-num {
      text-align: right;
    }
  }

  input {
    width: 100%;
    height: 33px;
    padding: 0 10px;
    border: 0;
    color: var(--erp-color-text-primary);
    background: transparent;
    outline-offset: -2px;

    &:focus {
      outline: 2px solid var(--erp-color-focus);
    }

    &.is-num {
      font-variant-numeric: tabular-nums;
      text-align: right;
    }

    &.is-manual {
      background: var(--erp-color-warning-soft);
    }
  }

  .col-index {
    width: 52px;
    color: var(--erp-color-text-secondary);
    background: var(--erp-color-surface-subtle);
    font-weight: 400;
    text-align: center;
  }

  .col-task_number {
    width: 150px;
  }

  .col-quantity,
  .col-unit_price {
    width: 112px;
  }

  .col-amount {
    width: 130px;
  }

  .col-unit {
    width: 80px;
  }

  .col-operation {
    width: 64px;
    text-align: center;
  }
}
</style>
