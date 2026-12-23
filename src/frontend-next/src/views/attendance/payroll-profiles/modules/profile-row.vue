<script setup lang="ts">
import type { EmployeePayrollProfileRow, PayType } from '@/types/attendance';
import type { DraftRow } from '../use-profiles';

/** 一位员工的薪资设置；不在屏幕上的行只占位 */
defineProps<{
  row: EmployeePayrollProfileRow;
  draft: DraftRow;
  showEditors: boolean;
  canManage: boolean;
  left: boolean;
}>();
const emit = defineEmits<{ edit: [change: Partial<DraftRow>]; leave: []; reinstate: [] }>();
</script>

<template>
  <tr :class="{ 'is-dirty': draft.dirty }">
    <td class="is-name" :title="row.display_name">
      {{ row.display_name }}
      <small v-if="row.left_at" class="block text-12px text-danger">离职 {{ row.left_at }}</small>
    </td>
    <template v-if="showEditors">
      <td>
        <ElSwitch
          :model-value="draft.is_factory_payroll"
          :aria-label="`${row.display_name}纳入工厂发薪`"
          :disabled="!canManage"
          @change="emit('edit', { is_factory_payroll: Boolean($event) })"
        />
      </td>
      <td>
        <ElSelect
          :model-value="draft.pay_type"
          :aria-label="`${row.display_name}计薪方式`"
          :disabled="!canManage"
          @change="emit('edit', { pay_type: $event as PayType })"
        >
          <ElOption label="计时" value="HOURLY" />
          <ElOption label="计件" value="PIECE" />
          <ElOption label="计时+计件" value="MIXED" />
        </ElSelect>
      </td>
      <td>
        <ElInputNumber
          :model-value="draft.base_salary"
          :aria-label="`${row.display_name}基础工资（元）`"
          :controls="false"
          :min="0"
          :step="100"
          :precision="2"
          :disabled="!canManage"
          @change="emit('edit', { base_salary: $event ?? 0 })"
        />
      </td>
      <td>
        <ElInputNumber
          :model-value="draft.full_attendance_bonus"
          :aria-label="`${row.display_name}全勤奖标准（元）`"
          :controls="false"
          :min="0"
          :step="50"
          :precision="2"
          placeholder="默认全厂"
          :disabled="!canManage"
          @change="emit('edit', { full_attendance_bonus: $event ?? null })"
        />
      </td>
      <td>
        <ElInputNumber
          :model-value="draft.social_security_personal"
          :aria-label="`${row.display_name}个人社保（元）`"
          :value-on-clear="row.social_security_personal"
          :controls="false"
          :min="0"
          :step="50"
          :precision="2"
          :disabled="!canManage"
          @change="emit('edit', { social_security_personal: $event ?? row.social_security_personal })"
        />
      </td>
      <td>
        <ElInputNumber
          :model-value="draft.special_additional_deduction"
          :aria-label="`${row.display_name}专项附加扣除（元/月）`"
          :controls="false"
          :min="0"
          :step="500"
          :precision="2"
          placeholder="0.00"
          :disabled="!canManage"
          @change="emit('edit', { special_additional_deduction: $event ?? 0 })"
        />
      </td>
      <td>
        <ElInput
          :model-value="draft.payroll_remark"
          :aria-label="`${row.display_name}发薪备注`"
          maxlength="250"
          placeholder="岗位或备注"
          :disabled="!canManage"
          @update:model-value="emit('edit', { payroll_remark: $event })"
        />
      </td>
      <td v-if="canManage" class="is-end">
        <ElButton v-if="left" size="small" type="primary" plain @click="emit('reinstate')">恢复在职</ElButton>
        <ElButton v-else size="small" type="danger" plain @click="emit('leave')">办理离职</ElButton>
      </td>
    </template>
    <td v-else :colspan="canManage ? 8 : 7" aria-hidden="true"></td>
  </tr>
</template>

<style scoped>
tr {
  height: 44px;
}

.is-dirty td {
  background: var(--erp-color-selected);
}
</style>
