<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/attendance';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FilterField from '@/components/list/filter-field.vue';
import type { PayType, WorkbenchEmployeeRow } from '@/types/attendance';
import { formatMoney } from '../../components/amount';

/** 一个人的估算工资怎么算出来的，以及调整底薪、社保和奖金 */
const props = defineProps<{ emp: WorkbenchEmployeeRow | null; month: string; canWrite: boolean }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();

const form = reactive({
  pay_type: 'HOURLY' as PayType,
  base_salary: 0 as number | null,
  social_security_personal: 0 as number | null,
  bonus: 0 as number | null
});
const saving = ref(false);
const error = ref('');

watch(open, shown => {
  const { emp } = props;
  if (!shown || !emp?.salary) return;
  error.value = '';
  form.pay_type = emp.pay_type || 'HOURLY';
  form.base_salary = emp.salary.base_salary;
  form.social_security_personal = emp.social_security_personal ?? 0;
  form.bonus = emp.salary.bonus;
});

const lines = computed(() => {
  const salary = props.emp?.salary;
  if (!salary) return [];
  const fines = salary.daily_fines ?? [];
  const advances = salary.daily_advances ?? [];
  const deducted = salary.deduct_days > 0 ? `（扣 ${salary.deduct_days} 天）` : '';
  return [
    { label: `基础工资（应出勤 ${salary.required_days} 天）`, value: `¥${formatMoney(salary.base_salary)}` },
    { label: '全勤奖', value: `+¥${formatMoney(salary.full_attendance_bonus)}` },
    { label: `考勤扣款${deducted}`, value: `-¥${formatMoney(salary.deduct_amount)}`, warn: salary.deduct_amount > 0 },
    {
      label: '当月罚款累计',
      value: `-¥${formatMoney(salary.daily_fine_total ?? 0)}`,
      warn: (salary.daily_fine_total ?? 0) > 0,
      items: fines.map(item => ({ ...item, reason: item.reason || '当日扣款' }))
    },
    {
      label: '当月预支累计',
      value: `-¥${formatMoney(salary.daily_advance_total ?? 0)}`,
      items: advances.map(item => ({ ...item, reason: item.reason || '当日预支' }))
    },
    { label: '奖金', value: `${salary.bonus >= 0 ? '+' : ''}¥${formatMoney(salary.bonus)}` }
  ];
});

async function saveSalary() {
  const { emp } = props;
  if (!props.canWrite || !emp?.salary || saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    await api.saveAttendanceSalaryAdjustment({
      month: props.month,
      user_id: emp.user_id,
      base_salary: Number(form.base_salary ?? emp.salary.base_salary),
      bonus: Number(form.bonus ?? 0),
      pay_type: form.pay_type,
      social_security_personal: Number(form.social_security_personal ?? emp.social_security_personal ?? 0)
    });
    ElMessage.success(`已保存 ${emp.name} 的设置并同步至员工薪资档案`);
    open.value = false;
    emit('saved');
  } catch (cause) {
    error.value = api.workbenchError(cause);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog v-model="open" :title="`${emp?.name || ''} · ${month} 工资明细`" :width="520">
    <template v-if="emp?.salary">
      <dl class="grid gap-8px">
        <div v-for="line in lines" :key="line.label">
          <div class="flex justify-between gap-12px">
            <dt>{{ line.label }}</dt>
            <dd class="tabular-nums" :class="{ 'text-danger': line.warn }">{{ line.value }}</dd>
          </div>
          <div
            v-for="item in line.items ?? []"
            :key="item.date"
            class="flex justify-between gap-12px pl-12px text-12px text-secondary"
          >
            <span>{{ item.date.slice(5) }} {{ item.reason }}</span>
            <span class="tabular-nums">-¥{{ formatMoney(item.amount) }}</span>
          </div>
        </div>
        <div class="flex justify-between gap-12px border-t-1 border-line border-solid pt-8px text-15px font-600">
          <dt>合计估算工资</dt>
          <dd class="tabular-nums">¥{{ formatMoney(emp.salary.final_salary) }}</dd>
        </div>
      </dl>
      <template v-if="canWrite">
        <div class="grid grid-cols-[136px_1fr_1fr_1fr] mt-16px gap-12px">
          <FilterField label="计薪方式">
            <ElSelect v-model="form.pay_type" aria-label="计薪方式">
              <ElOption label="计时" value="HOURLY" />
              <ElOption label="纯计件（免打卡）" value="PIECE" />
              <ElOption label="计时+计件" value="MIXED" />
            </ElSelect>
          </FilterField>
          <FilterField label="底薪">
            <ElInputNumber
              v-model="form.base_salary"
              class="!w-full"
              aria-label="底薪"
              :controls="false"
              :step="100"
              :min="0"
              :precision="2"
            />
          </FilterField>
          <FilterField label="个人社保">
            <ElInputNumber
              v-model="form.social_security_personal"
              class="!w-full"
              aria-label="个人社保"
              :controls="false"
              :step="50"
              :min="0"
              :precision="2"
            />
          </FilterField>
          <FilterField label="奖金">
            <ElInputNumber
              v-model="form.bonus"
              class="!w-full"
              aria-label="奖金"
              :controls="false"
              :step="50"
              :precision="2"
            />
          </FilterField>
        </div>
        <p class="mt-8px text-12px text-secondary">
          修改计薪方式（纯计件免打卡不计旷工）、底薪、个人社保将自动双向同步至「薪资档案」。
        </p>
      </template>
      <ElAlert v-if="error" class="mt-12px" type="error" :title="error" show-icon :closable="false" />
    </template>
    <template #footer>
      <ElButton @click="open = false">关闭</ElButton>
      <ElButton v-if="canWrite" type="primary" :loading="saving" @click="saveSalary">保存并同步员工档案</ElButton>
    </template>
  </AppWindowDialog>
</template>
