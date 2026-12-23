<script setup lang="ts">
import { computed } from 'vue';
import type { WorkbenchEmployeeRow } from '@/types/attendance';
import { formatMoney } from '../../components/amount';
import { dayView } from '../month-view';
import type { DayColumn } from '../month-view';

const props = defineProps<{
  emp: WorkbenchEmployeeRow;
  columns: DayColumn[];
  canSeePay: boolean;
  canWrite: boolean;
}>();
const emit = defineEmits<{ openDay: [ymd: string]; openSalary: [] }>();

const days = computed(() => props.columns.map(column => dayView(props.emp, column, props.canWrite)));

const warnings = computed(() =>
  [
    { text: '缺', count: props.emp.missing_count },
    { text: '迟', count: props.emp.late_count },
    { text: '早', count: props.emp.early_count }
  ].filter(item => item.count)
);

/** 看不到工资列的人，在合计里看扣款和预支 */
const moneyNotes = computed(() => {
  if (props.canSeePay) return [];
  const fine = props.emp.daily_fine_total ?? 0;
  const advance = props.emp.daily_advance_total ?? 0;
  return [
    fine > 0 && { text: `罚¥${fine}`, tone: 'danger' },
    advance > 0 && { text: `支¥${advance}`, tone: 'primary' }
  ].filter(note => note !== false);
});

const salaryNotes = computed(() => {
  const { salary } = props.emp;
  if (!salary) return [];
  const fine = props.emp.daily_fine_total ?? 0;
  const advance = props.emp.daily_advance_total ?? 0;
  const configured = salary.salary_configured !== false;
  return [
    configured && salary.full_attendance_bonus > 0 && { text: `全勤+${salary.full_attendance_bonus}`, tone: 'success' },
    configured && salary.deduct_days > 0 && { text: `扣${salary.deduct_days}天`, tone: 'danger' },
    fine > 0 && { text: `罚¥${fine}`, tone: 'danger' },
    advance > 0 && { text: `支¥${advance}`, tone: 'primary' },
    configured && salary.bonus !== 0 && { text: `${salary.bonus > 0 ? '+' : ''}奖${salary.bonus}`, tone: 'primary' },
    !configured && fine <= 0 && advance <= 0 && { text: '点此设置', tone: 'secondary' }
  ].filter(note => note !== false);
});
</script>

<template>
  <tr>
    <td class="is-name col-name" :title="emp.name">
      <span class="block truncate font-600">{{ emp.name }}</span>
      <small v-if="emp.pay_type === 'PIECE'" class="block text-12px text-warning">纯计件</small>
    </td>
    <td
      v-for="day in days"
      :key="day.ymd"
      class="col-day"
      :class="{ 'is-rest': day.isRest, 'is-abnormal': day.cell?.is_abnormal }"
      :title="day.title"
      @click="emit('openDay', day.ymd)"
    >
      <template v-if="day.cell || day.badge">
        <span v-if="day.marks.length" class="marks" aria-hidden="true">
          <i v-for="mark in day.marks" :key="mark.key" :class="`is-${mark.key}`">{{ mark.text }}</i>
        </span>
        <span
          v-if="day.badge"
          class="block text-12px"
          :class="{ 'text-danger': day.cell?.is_abnormal, 'text-success': day.badgeRest }"
        >
          {{ day.badge }}
        </span>
        <template v-if="day.punched">
          <span class="punch" :class="{ 'text-danger': day.cell?.in_warn }">{{ day.cell?.in_time || '—' }}</span>
          <span class="punch" :class="{ 'text-danger': day.cell?.out_warn }">{{ day.cell?.out_time || '—' }}</span>
        </template>
      </template>
      <span v-else class="text-secondary">—</span>
    </td>
    <td class="is-end col-total">
      <template v-if="emp.pay_type === 'PIECE' && emp.attendance_days === 0">
        <span class="block font-600">纯计件</span>
        <small class="block text-12px text-secondary">免打卡</small>
      </template>
      <template v-else>
        <span class="block font-600">
          {{ emp.attendance_days }}
          <small v-if="emp.salary?.required_days" class="text-12px text-secondary font-400">
            /{{ emp.salary.required_days }}
          </small>
          天
        </span>
        <small v-if="(emp.overtime_hours ?? 0) > 0" class="block text-12px text-primary">
          加班 {{ emp.overtime_hours }}h
        </small>
        <small v-if="warnings.length" class="block text-12px text-danger">
          <span v-for="item in warnings" :key="item.text" class="mx-2px">{{ item.text }}{{ item.count }}</span>
        </small>
        <small v-if="moneyNotes.length" class="block text-12px">
          <span v-for="note in moneyNotes" :key="note.text" class="mx-2px" :class="`text-${note.tone}`">
            {{ note.text }}
          </span>
        </small>
      </template>
    </td>
    <td v-if="canSeePay" class="is-end col-salary">
      <button v-if="emp.salary" type="button" class="salary" @click="emit('openSalary')">
        <span class="block font-600" :class="{ 'text-secondary': emp.salary.salary_configured === false }">
          {{ emp.salary.salary_configured === false ? '未设底薪' : `¥${formatMoney(emp.salary.final_salary)}` }}
        </span>
        <small class="block text-12px">
          <span v-for="note in salaryNotes" :key="note.text" class="ml-4px" :class="`text-${note.tone}`">
            {{ note.text }}
          </span>
        </small>
      </button>
    </td>
  </tr>
</template>

<style scoped lang="scss">
td.col-day {
  position: relative;
  cursor: pointer;

  &.is-abnormal {
    background: var(--erp-color-warning-soft);
  }

  &:hover {
    outline: 1px solid var(--erp-color-brand);
    outline-offset: -1px;
  }
}

.punch {
  display: block;
  font-size: 12px;
  line-height: 17px;
}

.marks {
  display: flex;
  justify-content: center;
  gap: 2px;

  i {
    padding: 0 2px;
    border-radius: 3px;
    font-size: 11px;
    font-style: normal;
    line-height: 15px;
  }

  .is-fine {
    color: var(--erp-color-danger);
    background: var(--erp-color-danger-soft);
  }

  .is-advance {
    color: var(--erp-color-info);
    background: var(--erp-color-info-soft);
  }

  .is-patch {
    color: var(--erp-color-warning);
    background: var(--erp-tag-warning-background);
  }

  .is-image {
    color: var(--erp-status-neutral-text);
    background: var(--erp-status-neutral-background);
  }
}

.salary {
  width: 100%;
  background: transparent;
  text-align: right;

  &:hover {
    color: var(--erp-color-brand);
  }
}
</style>
