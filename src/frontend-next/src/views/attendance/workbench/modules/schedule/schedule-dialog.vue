<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FilterField from '@/components/list/filter-field.vue';
import { monthLabel } from '../../../attendancePresentation';
import ScheduleCalendar from './schedule-calendar.vue';
import { timeText } from './schedule-days';
import { useSchedule } from './use-schedule';

/** 按部门设当月哪天上班、哪天休息 */
const props = defineProps<{ month: string }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();

const {
  loading,
  saving,
  deleting,
  error,
  items,
  departmentOptions,
  wecomRules,
  activeId,
  selectedDate,
  selectedDay,
  selectedWeComRuleId,
  startTime,
  endTime,
  draft,
  selectExisting,
  startNewRule,
  applyWeComRule,
  applyPreset,
  setDayKind,
  toggleDay,
  updateDayPeriod,
  saveCurrent,
  removeCurrent
} = useSchedule({ open: () => open.value, month: () => props.month, saved: () => emit('saved') });

function scopeText() {
  if (draft.departments.length) return draft.departments.join('、');
  return draft.is_default ? '未单独指定规则的全部工厂部门' : '暂未选择部门';
}
</script>

<template>
  <AppWindowDialog v-model="open" :title="`${monthLabel(month)} · 按部门排班与节假日设置`" :width="860">
    <p v-if="loading" class="py-36px text-center text-secondary" role="status">正在读取 {{ month }} 排班规则…</p>
    <div v-else class="grid gap-14px">
      <div class="flex flex-wrap items-center gap-8px" role="group" aria-label="排班规则">
        <ElButton
          v-for="item in items"
          :key="item.id"
          class="!ml-0"
          :type="activeId === item.id ? 'primary' : undefined"
          :plain="activeId === item.id"
          :aria-pressed="activeId === item.id"
          @click="selectExisting(item)"
        >
          {{ item.name }}{{ item.is_default ? '（默认）' : `（${item.departments.length} 部门）` }}
        </ElButton>
        <ElButton class="!ml-0" @click="startNewRule()">新建排班规则</ElButton>
      </div>

      <div class="grid grid-cols-[200px_minmax(0,1fr)_auto] items-start gap-12px">
        <FilterField label="规则名称">
          <ElInput
            v-model="draft.name"
            aria-label="规则名称"
            placeholder="例如：车间生产班 / 职能行政班"
            maxlength="100"
          />
        </FilterField>
        <FilterField label="生效部门（可多选，不选则仅作为默认规则）">
          <ElSelect
            v-model="draft.departments"
            aria-label="生效部门"
            multiple
            filterable
            allow-create
            default-first-option
            collapse-tags
            collapse-tags-tooltip
            placeholder="选择该规则生效的部门"
          >
            <ElOption v-for="name in departmentOptions" :key="name" :label="name" :value="name" />
          </ElSelect>
        </FilterField>
        <FilterField label="其余部门默认">
          <ElSwitch v-model="draft.is_default" aria-label="其余部门默认" />
        </FilterField>
      </div>

      <div class="flex flex-wrap items-center gap-x-20px gap-y-8px">
        <div class="flex items-center gap-8px">
          <ElSelect
            v-model="selectedWeComRuleId"
            class="!w-180px"
            aria-label="企微规则"
            clearable
            placeholder="选择已存企微规则"
          >
            <ElOption
              v-for="rule in wecomRules"
              :key="rule.id"
              :label="rule.name"
              :value="String(rule.id)"
              :disabled="!rule.can_import"
            />
          </ElSelect>
          <ElButton :disabled="!selectedWeComRuleId" @click="applyWeComRule">套用</ElButton>
        </div>
        <div class="flex items-center gap-8px">
          <span class="text-secondary">上下班</span>
          <input v-model="startTime" class="time-input" type="time" aria-label="上班时间" />
          <span>至</span>
          <input v-model="endTime" class="time-input" type="time" aria-label="下班时间" />
          <ElButton @click="applyPreset([1, 2, 3, 4, 5, 6])">单休（周日休）</ElButton>
          <ElButton class="!ml-0" @click="applyPreset([1, 2, 3, 4, 5])">双休（周六日休）</ElButton>
        </div>
      </div>

      <div class="grid grid-cols-[minmax(0,1fr)_216px] gap-16px">
        <ScheduleCalendar v-model="selectedDate" :month="month" :days="draft.days" @toggle="toggleDay" />
        <aside v-if="selectedDay" class="flex-col gap-10px border-l-1 border-line border-solid pl-16px">
          <strong class="font-600">{{ selectedDay.date }}</strong>
          <ElRadioGroup
            :model-value="selectedDay.kind"
            aria-label="当天安排"
            @update:model-value="setDayKind(selectedDay, $event as 'WORK' | 'REST')"
          >
            <ElRadioButton value="WORK">工作日</ElRadioButton>
            <ElRadioButton value="REST">休息/节假日</ElRadioButton>
          </ElRadioGroup>
          <template v-if="selectedDay.kind === 'WORK' && selectedDay.periods[0]">
            <FilterField label="当日上班时间">
              <input
                class="time-input"
                type="time"
                aria-label="当日上班时间"
                :value="timeText(selectedDay.periods[0].start_sec)"
                @change="updateDayPeriod(selectedDay, 'start_sec', ($event.target as HTMLInputElement).value)"
              />
            </FilterField>
            <FilterField label="当日下班时间">
              <input
                class="time-input"
                type="time"
                aria-label="当日下班时间"
                :value="timeText(selectedDay.periods[0].end_sec)"
                @change="updateDayPeriod(selectedDay, 'end_sec', ($event.target as HTMLInputElement).value)"
              />
            </FilterField>
          </template>
          <p v-else class="text-secondary">员工当天未打卡不算旷工、不扣工资。</p>
          <div class="mt-auto text-12px text-secondary">
            <p>适用范围：{{ scopeText() }}</p>
            <p v-if="draft.source_rule_name">参考来源：企微「{{ draft.source_rule_name }}」</p>
          </div>
        </aside>
      </div>
    </div>
    <ElAlert v-if="error" class="mt-12px" type="error" :title="error" show-icon :closable="false" />

    <template #footer>
      <ElButton v-if="draft.id" class="mr-auto" type="danger" plain :loading="deleting" @click="removeCurrent">
        删除此规则
      </ElButton>
      <ElButton @click="open = false">关闭</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="loading" @click="saveCurrent">
        保存「{{ draft.name || '当前规则' }}」
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.time-input {
  width: 112px;
  height: 32px;
  padding: 0 8px;
  border: 1px solid var(--erp-input-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-input-text);
  background: var(--erp-input-background);
}
</style>
