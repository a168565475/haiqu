<script setup lang="ts">
import type { EmployeeOption, ProductionTaskOptions } from '@/types/productionTask';
import { deliveryMethodLabels, priorityOptions, taxRates } from '../../task-labels';
import type { Plan } from '../create-model';

const plan = defineModel<Plan>({ required: true });
const taskNumberSuffix = defineModel<string>('taskNumberSuffix', { required: true });
defineProps<{
  options: ProductionTaskOptions | null;
  salespeople: EmployeeOption[];
  /** 从销售订单创建时，业务员和下单日期沿用订单，不能改 */
  manual: boolean;
}>();
</script>

<template>
  <ElForm label-position="top" class="field-grid">
    <ElFormItem label="生产任务单号" required>
      <ElPopover placement="bottom-start" trigger="focus" :width="260">
        <template #reference>
          <ElInput v-model="taskNumberSuffix" maxlength="48" placeholder="26199 或 26199-1" aria-label="生产任务单号">
            <template #prepend>HT</template>
          </ElInput>
        </template>
        <strong class="font-500">最近五个编号</strong>
        <ol class="mt-4px">
          <li v-for="number in options?.recent_task_numbers?.slice(0, 5)" :key="number">{{ number }}</li>
          <li v-if="!options?.recent_task_numbers?.length" class="text-secondary">暂无历史编号</li>
        </ol>
      </ElPopover>
    </ElFormItem>
    <ElFormItem label="生产跟单员" required>
      <ElSelect
        v-model="plan.followerIds"
        multiple
        filterable
        collapse-tags
        collapse-tags-tooltip
        placeholder="请选择"
        aria-label="生产跟单员"
      >
        <ElOption
          v-for="employee in options?.employees || []"
          :key="employee.id"
          :value="employee.id"
          :label="employee.display_name"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="业务员" required>
      <ElSelect v-model="plan.salespersonId" filterable placeholder="请选择" aria-label="业务员" :disabled="!manual">
        <ElOption
          v-for="employee in salespeople"
          :key="employee.id"
          :value="employee.id"
          :label="employee.display_name"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="下单日期" required>
      <ElDatePicker
        v-model="plan.orderDate"
        type="date"
        value-format="YYYY-MM-DD"
        aria-label="下单日期"
        :disabled="!manual"
      />
    </ElFormItem>
    <ElFormItem label="交期" required>
      <ElDatePicker v-model="plan.deliveryDate" type="date" value-format="YYYY-MM-DD" aria-label="交期" />
    </ElFormItem>
    <ElFormItem label="计划开始">
      <ElDatePicker v-model="plan.plannedStartDate" type="date" value-format="YYYY-MM-DD" aria-label="计划开始" />
    </ElFormItem>
    <ElFormItem label="计划完工">
      <ElDatePicker v-model="plan.plannedEndDate" type="date" value-format="YYYY-MM-DD" aria-label="计划完工" />
    </ElFormItem>
    <ElFormItem label="优先级">
      <ElSelect v-model="plan.productionPriority" aria-label="生产优先级">
        <ElOption v-for="item in priorityOptions" :key="item.value" v-bind="item" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="生产批号">
      <ElInput v-model="plan.productionBatchNumber" maxlength="100" aria-label="生产批号" />
    </ElFormItem>
    <ElFormItem label="交货方式" required>
      <ElSelect v-model="plan.deliveryMethod" aria-label="交货方式">
        <ElOption v-for="(label, value) in deliveryMethodLabels" :key="value" :label="label" :value="value" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="订单误差" required>
      <ElInput v-model="plan.tolerance" aria-label="订单误差"><template #append>%</template></ElInput>
    </ElFormItem>
    <ElFormItem label="是否含税" required>
      <ElSelect v-model="plan.includesTax" aria-label="是否含税">
        <ElOption label="含税" :value="true" />
        <ElOption label="不含税" :value="false" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="plan.includesTax" label="税率" required>
      <ElSelect v-model="plan.taxRate" placeholder="请选择税率" aria-label="税率">
        <ElOption v-for="rate in taxRates" :key="rate" :value="rate" :label="`${rate}%`" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="是否返单" required>
      <ElSelect v-model="plan.isRepeat" aria-label="是否返单">
        <ElOption label="是" :value="true" />
        <ElOption label="否" :value="false" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="manual" label="产前确认样">
      <ElSelect v-model="plan.preproductionSample" aria-label="产前确认样">
        <ElOption label="是" :value="true" />
        <ElOption label="否" :value="false" />
      </ElSelect>
    </ElFormItem>
  </ElForm>
</template>
