<script setup lang="ts">
import { computed } from 'vue';
import { focusTableInputBelow } from '@/utils/tableInputFocus';
import { formatWageMoney } from '@/utils/wageMoney';
import FabricPlanColors from '@/components/outsourcing/FabricPlanColors.vue';
import CuttingGroupCell from '@/components/workshop/CuttingGroupCell.vue';
import WageLineColorCell from '@/components/workshop/WageLineColorCell.vue';
import { quantityText } from '../../report-list/report-format';
import { assemblyLines } from '../report-rows';
import { injectReportForm } from '../use-report-form';
import AssemblyLineCell from './assembly-line-cell.vue';
import QuantityCell from './quantity-cell.vue';

/** 工序明细：要填的列排在右侧，数量、进度和金额固定不随横向滚动 */
const {
  scheme,
  form,
  reportRows,
  isAssembly,
  employeeOptions,
  inactiveEmployeeNames,
  unavailableEmployees,
  selectEmployees,
  commonAssemblyLine,
  setAssemblyLine,
  orderQuantity,
  progressPercent,
  rowAmount
} = injectReportForm();
/** 只有金工管件有切割长度，别的车间不占位置 */
const hasCuttingLength = computed(() => reportRows.value.some(row => row.line?.cutting_length_mm));
</script>

<template>
  <ElTable
    class="wr-work-report-table"
    :data="reportRows"
    row-key="key"
    height="100%"
    empty-text="请先选择范围并取得工价方案"
    @keydown.down.enter="focusTableInputBelow"
  >
    <ElTableColumn type="index" label="#" width="44" />
    <ElTableColumn label="名称 / 部位" min-width="132">
      <template #default="{ row }">
        <CuttingGroupCell
          :label="row.line?.display_name || '—'"
          single-line
          :components="row.line?.cutting_summary ?? row.line?.cutting_components"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="hasCuttingLength" label="切割长度" width="88" align="right">
      <template #default="{ row }">
        <span data-testid="cutting-length">
          {{ row.line?.cutting_length_mm ? `${row.line.cutting_length_mm} mm` : '—' }}
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="颜色" width="96">
      <template #default="{ row }">
        <FabricPlanColors v-if="row.colorInfo" v-bind="row.colorInfo" label="产品颜色" />
        <WageLineColorCell v-else-if="row.line" :line="row.line" />
        <span v-else>—</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="工序" min-width="110">
      <template #default="{ row }">
        <div class="py-5px leading-18px">
          <span class="block" :data-operation="row.line?.operation_name">{{ row.line?.operation_name || '—' }}</span>
          <span v-if="row.line?.production_description" class="block text-12px text-secondary">
            {{ row.line.production_description }}
          </span>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="工价" width="68" align="right">
      <template #default="{ row }">{{ formatWageMoney(row.line?.declared_price) }}</template>
    </ElTableColumn>
    <ElTableColumn label="订单数量" width="92" align="right">
      <template #default="{ row }">{{ orderQuantity(row.line) }}</template>
    </ElTableColumn>
    <ElTableColumn label="需完成次数" width="84" align="right">
      <template #default="{ row }">{{ quantityText(row.line?.required_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn label="累计报工" width="76" align="right">
      <template #default="{ row }">{{ quantityText(row.line?.cumulative_quantity || '0') }}</template>
    </ElTableColumn>
    <ElTableColumn label="员工" min-width="184">
      <template #default="{ row }">
        <ElSelect
          class="max-w-240px"
          :model-value="row.multiple ? row.employeeIds : row.entries[0].workshop_employee_id"
          aria-label="选择报工员工"
          filterable
          popper-class="wr-report-employee-options"
          :multiple="row.multiple"
          :collapse-tags="row.multiple"
          :collapse-tags-tooltip="row.multiple"
          :max-collapse-tags="4"
          @update:model-value="selectEmployees(row, $event)"
        >
          <ElOption
            v-for="id in unavailableEmployees(row)"
            :key="id"
            :label="`${inactiveEmployeeNames[id]}（已不可用）`"
            :value="id"
            :disabled="!row.multiple"
          />
          <ElOption v-for="item in employeeOptions" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn v-if="isAssembly" label="装配线" width="148">
      <template #header>
        <div class="flex-y-center gap-6px" data-testid="assembly-line-header">
          <span class="shrink-0">装配线</span>
          <ElSelect
            :model-value="commonAssemblyLine"
            :disabled="!scheme || !form.lines.length"
            size="small"
            placeholder="统一"
            aria-label="统一选择装配线"
            @update:model-value="setAssemblyLine"
          >
            <ElOption v-for="line in assemblyLines" :key="line" :label="`${line}线`" :value="line" />
          </ElSelect>
        </div>
      </template>
      <template #default="{ row }"><AssemblyLineCell :row="row" /></template>
    </ElTableColumn>
    <ElTableColumn label="本次报工" width="132" fixed="right">
      <template #default="{ row }"><QuantityCell :row="row" /></template>
    </ElTableColumn>
    <ElTableColumn label="进度" width="60" align="right" fixed="right">
      <template #default="{ row }">{{ progressPercent(row.scheme_line_id) }}%</template>
    </ElTableColumn>
    <ElTableColumn label="金额" width="92" align="right" fixed="right">
      <template #default="{ row }">
        <strong class="font-500">{{ formatWageMoney(rowAmount(row)) }}</strong>
      </template>
    </ElTableColumn>
  </ElTable>
</template>

<style scoped lang="scss">
.wr-work-report-table {
  :deep(.cell) {
    padding: 0 8px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 16px;
  }
}
</style>
