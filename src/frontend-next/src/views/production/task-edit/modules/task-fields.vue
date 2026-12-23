<script setup lang="ts">
import type { EmployeeOption } from '@/types/productionTask';
import { deliveryMethodLabels, priorityOptions, taxRates } from '../../task-labels';
import type { EditForm } from '../edit-model';

/** 任务资料和生产安排的字段 */
const form = defineModel<EditForm>({ required: true });
defineProps<{
  followers: EmployeeOption[];
  salespeople: EmployeeOption[];
  sourceOrder: string;
  /** 业务员、下单日期、产前样由销售订单决定 */
  sourceLocked: boolean;
  canEdit: (field: string) => boolean;
}>();
</script>

<template>
  <ElForm label-position="top" class="field-grid">
    <ElFormItem label="生产任务单号">
      <ElInput
        v-model="form.task_number"
        aria-label="生产任务单号"
        maxlength="50"
        :disabled="!canEdit('task_number')"
      />
    </ElFormItem>
    <ElFormItem label="来源订单">
      <span class="truncate" :title="sourceOrder">{{ sourceOrder }}</span>
    </ElFormItem>
    <ElFormItem label="业务员" required>
      <ElSelect
        v-model="form.salesperson_id"
        aria-label="业务员"
        filterable
        :disabled="sourceLocked || !canEdit('salesperson_id')"
      >
        <ElOption
          v-for="employee in salespeople"
          :key="employee.id"
          :label="employee.display_name"
          :value="employee.id"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="跟单员" required>
      <ElSelect
        v-model="form.follower_ids"
        aria-label="跟单员"
        multiple
        filterable
        collapse-tags
        collapse-tags-tooltip
        :disabled="!canEdit('follower_ids')"
      >
        <ElOption v-for="item in followers" :key="item.id" :label="item.display_name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="下单日期" required>
      <ElDatePicker
        v-model="form.order_date"
        aria-label="下单日期"
        type="date"
        value-format="YYYY-MM-DD"
        :disabled="sourceLocked || !canEdit('order_date')"
      />
    </ElFormItem>
    <ElFormItem label="预计交期" required>
      <ElDatePicker
        v-model="form.delivery_date"
        aria-label="预计交期"
        type="date"
        value-format="YYYY-MM-DD"
        :disabled="!canEdit('delivery_date')"
      />
    </ElFormItem>
    <ElFormItem label="计划开工">
      <ElDatePicker
        v-model="form.planned_start_date"
        aria-label="计划开工"
        type="date"
        value-format="YYYY-MM-DD"
        :disabled="!canEdit('planned_start_date')"
      />
    </ElFormItem>
    <ElFormItem label="计划完工">
      <ElDatePicker
        v-model="form.planned_end_date"
        aria-label="计划完工"
        type="date"
        value-format="YYYY-MM-DD"
        :disabled="!canEdit('planned_end_date')"
      />
    </ElFormItem>
    <ElFormItem label="优先级">
      <ElSelect v-model="form.production_priority" aria-label="生产优先级" :disabled="!canEdit('production_priority')">
        <ElOption v-for="item in priorityOptions" :key="item.value" v-bind="item" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="生产批号">
      <ElInput
        v-model="form.production_batch_number"
        aria-label="生产批号"
        maxlength="100"
        :disabled="!canEdit('production_batch_number')"
      />
    </ElFormItem>
    <ElFormItem label="交货方式">
      <ElSelect v-model="form.delivery_method" aria-label="交货方式" :disabled="!canEdit('delivery_method')">
        <ElOption v-for="(label, value) in deliveryMethodLabels" :key="value" :label="label" :value="value" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="订单误差" required>
      <ElInput
        v-model="form.order_tolerance_percent"
        aria-label="订单误差"
        :disabled="!canEdit('order_tolerance_percent')"
      >
        <template #append>%</template>
      </ElInput>
    </ElFormItem>
    <ElFormItem label="含税">
      <ElSelect v-model="form.includes_tax" aria-label="含税" :disabled="!canEdit('includes_tax')">
        <ElOption label="含税" :value="true" />
        <ElOption label="不含税" :value="false" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="form.includes_tax" label="税率" required>
      <ElSelect v-model="form.tax_rate" aria-label="税率" placeholder="请选择税率" :disabled="!canEdit('tax_rate')">
        <ElOption v-for="rate in taxRates" :key="rate" :label="`${rate}%`" :value="rate" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="返单">
      <ElSelect v-model="form.is_repeat_order" aria-label="返单" :disabled="!canEdit('is_repeat_order')">
        <ElOption label="是" :value="true" />
        <ElOption label="否" :value="false" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem v-if="!sourceLocked" label="产前样">
      <ElSelect
        v-model="form.preproduction_sample_required"
        aria-label="产前样"
        :disabled="!canEdit('preproduction_sample_required')"
      >
        <ElOption label="需要" :value="true" />
        <ElOption label="不需要" :value="false" />
      </ElSelect>
    </ElFormItem>
  </ElForm>
</template>
