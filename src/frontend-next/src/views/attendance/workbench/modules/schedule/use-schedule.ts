import { computed, reactive, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/attendance';
import type { AttendanceRuleOption, RuleScheduleItem, ScheduleDay } from '@/types/attendance';
import { copyDays, daysFromWeekdays, firstPeriod, timeText, toSeconds } from './schedule-days';

const DEFAULT_NAME = '全厂默认排班';
const NEW_RULE = '__new__';

/** 某个月按部门的排班规则：读取、套用、改某一天、保存和删除 */
export function useSchedule(source: { open: () => boolean; month: () => string; saved: () => void }) {
  const loading = ref(false);
  const saving = ref(false);
  const deleting = ref(false);
  const error = ref('');

  const items = ref<RuleScheduleItem[]>([]);
  const departmentOptions = ref<string[]>([]);
  const wecomRules = ref<AttendanceRuleOption[]>([]);
  const activeId = ref(NEW_RULE);
  const selectedDate = ref('');
  const selectedWeComRuleId = ref('');
  const startTime = ref('08:00');
  const endTime = ref('17:00');

  const draft = reactive({
    id: '',
    name: '',
    is_default: false,
    departments: [] as string[],
    days: [] as ScheduleDay[],
    source_rule_id: null as number | null,
    source_rule_name: ''
  });

  const selectedDay = computed(() => draft.days.find(day => day.date === selectedDate.value) ?? null);

  function showDays(days: ScheduleDay[]) {
    draft.days = copyDays(days);
    const period = firstPeriod(draft.days);
    if (!period) return;
    startTime.value = timeText(period.start_sec);
    endTime.value = timeText(period.end_sec);
  }

  const selectFirstDay = () => {
    selectedDate.value = draft.days[0]?.date ?? '';
  };

  function selectExisting(item: RuleScheduleItem) {
    activeId.value = item.id;
    draft.id = item.id;
    draft.name = item.name;
    draft.is_default = item.is_default;
    draft.departments = [...item.departments];
    draft.source_rule_id = item.source_rule_id;
    draft.source_rule_name = item.source_rule_name;
    selectedWeComRuleId.value = item.source_rule_id ? String(item.source_rule_id) : '';
    error.value = '';
    showDays(item.days);
    selectFirstDay();
  }

  function startNewRule(defaultName = '') {
    const count = items.value.length;
    activeId.value = NEW_RULE;
    draft.id = '';
    draft.name = defaultName || (count === 0 ? DEFAULT_NAME : `排班规则 ${count + 1}`);
    draft.is_default = count === 0;
    draft.departments = [];
    draft.source_rule_id = null;
    draft.source_rule_name = '';
    selectedWeComRuleId.value = '';
    startTime.value = '08:00';
    endTime.value = '17:00';
    error.value = '';
    draft.days = daysFromWeekdays(source.month(), [1, 2, 3, 4, 5, 6], {
      start_sec: 8 * 3600,
      end_sec: 17 * 3600
    });
    selectFirstDay();
  }

  async function loadData(keepId?: string) {
    if (!source.open()) return;
    const month = source.month();
    loading.value = true;
    try {
      const result = await api.getRuleSchedules(month);
      if (month !== source.month()) return;
      items.value = result.items;
      departmentOptions.value = result.department_options;
      wecomRules.value = result.wecom_rules;
      const target = keepId ? result.items.find(item => item.id === keepId) : result.items[0];
      if (target) {
        selectExisting(target);
        return;
      }
      startNewRule(result.legacy?.name);
      if (!result.legacy) return;
      draft.days = copyDays(result.legacy.days);
      draft.source_rule_id = result.legacy.source_rule_id;
      draft.source_rule_name = result.legacy.source_rule_name;
      selectFirstDay();
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      if (month === source.month()) loading.value = false;
    }
  }

  function applyWeComRule() {
    const rule = wecomRules.value.find(item => String(item.id) === selectedWeComRuleId.value);
    if (!rule) return;
    if (!rule.can_import) {
      ElMessage.warning(rule.reason || '该企微规则暂不可直接导入');
      return;
    }
    draft.source_rule_id = rule.id;
    draft.source_rule_name = rule.name;
    const untouchedName = !draft.name || draft.name.startsWith('排班规则') || draft.name === DEFAULT_NAME;
    if (!draft.id && untouchedName) draft.name = rule.name;
    showDays(rule.days);
    ElMessage.success(`已套用企微规则「${rule.name}」，可继续在下方日历点击调整节假日`);
  }

  function applyPreset(weekdays: number[]) {
    const start = toSeconds(startTime.value);
    const end = toSeconds(endTime.value);
    if (start === null || end === null || start >= end) {
      ElMessage.warning('下班时间必须晚于上班时间');
      return;
    }
    draft.days = daysFromWeekdays(source.month(), weekdays, { start_sec: start, end_sec: end });
  }

  function setDayKind(day: ScheduleDay, kind: 'WORK' | 'REST') {
    day.kind = kind;
    if (kind === 'REST') {
      day.periods = [];
      return;
    }
    const start = toSeconds(startTime.value) ?? 8 * 3600;
    const end = toSeconds(endTime.value) ?? 17 * 3600;
    day.periods = [{ start_sec: start, end_sec: end > start ? end : start + 3600 }];
  }

  const toggleDay = (day: ScheduleDay) => setDayKind(day, day.kind === 'WORK' ? 'REST' : 'WORK');

  function updateDayPeriod(day: ScheduleDay, side: 'start_sec' | 'end_sec', value: string) {
    const seconds = toSeconds(value);
    if (seconds !== null && day.periods[0]) day.periods[0][side] = seconds;
  }

  function invalidReason() {
    if (!draft.name.trim()) return '请填写规则名称（例如：车间生产班、职能行政班）';
    if (!draft.is_default && !draft.departments.length) {
      return '请至少选择一个适用部门，或勾选「作为其余部门默认规则」';
    }
    return '';
  }

  async function saveCurrent() {
    if (saving.value) return;
    error.value = invalidReason();
    if (error.value) return;
    const month = source.month();
    saving.value = true;
    try {
      const payload = {
        month,
        name: draft.name.trim(),
        is_default: draft.is_default,
        departments: draft.departments,
        days: draft.days,
        source_rule_id: draft.source_rule_id,
        source_rule_name: draft.source_rule_name
      };
      const saved = draft.id ? await api.updateRuleSchedule(draft.id, payload) : await api.createRuleSchedule(payload);
      ElMessage.success(`已保存「${saved.name}」的 ${month} 排班`);
      source.saved();
      await loadData(saved.id);
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      saving.value = false;
    }
  }

  async function removeCurrent() {
    if (!draft.id || deleting.value) return;
    const confirmed = await ElMessageBox.confirm(
      `确认删除 ${source.month()} 的排班规则「${draft.name}」吗？`,
      '删除确认',
      { type: 'warning' }
    ).catch(() => false);
    if (!confirmed) return;
    deleting.value = true;
    error.value = '';
    try {
      await api.deleteRuleSchedule(draft.id);
      ElMessage.success('已删除该排班规则');
      source.saved();
      await loadData();
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      deleting.value = false;
    }
  }

  watch(
    [source.open, source.month],
    ([open]) => {
      error.value = '';
      if (open) loadData();
    },
    { immediate: true }
  );

  return {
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
  };
}
