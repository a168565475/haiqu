<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElCheckboxGroup,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElSelect,
  ElTabPane,
  ElTabs,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import * as api from '@/api/attendance'
import type { DeductionRule } from '@/types/attendance'

type RuleTab = 'rules' | 'departments'
const props = defineProps<{ modelValue: boolean; initialTab?: RuleTab }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [] }>()

const activeTab = ref<RuleTab>(props.initialTab ?? 'rules')
const loading = ref(false)
const saving = ref(false)

const form = reactive({
  included_text: '',
  excluded_text: '',
  workday_basis: 'SCHEDULE' as DeductionRule['workday_basis'],
  default_full_attendance_bonus: 100,
  late_mode: 'PER_MINUTE' as DeductionRule['late_mode'],
  late_grace_minutes: 5,
  late_per_minute_amount: 1,
  late_free_times: 0,
  late_amount: 0,
  early_mode: 'PER_MINUTE' as DeductionRule['early_mode'],
  early_grace_minutes: 0,
  early_per_minute_amount: 1,
  early_free_times: 0,
  early_amount: 0,
  missing_free_patches: 3,
  missing_mode: 'HALF_DAY' as DeductionRule['missing_mode'],
  missing_amount: 0,
  absent_mode: 'MULTIPLIER' as DeductionRule['absent_mode'],
  absent_multiplier: 3,
  absent_amount: 0,
  leave_mode: 'OVER_REST_QUOTA' as DeductionRule['leave_mode'],
  monthly_free_rest_days: 4,
  leave_amount: 0,
  full_bonus_disqualifiers: ['ABSENT', 'LEAVE', 'MISSING'] as DeductionRule['full_bonus_disqualifiers'],
  full_bonus_max_late: 0,
  full_bonus_max_early: 0,
})

async function loadRule() {
  loading.value = true
  try {
    const r = await api.getDeductionRule()
    form.included_text = (r.included_departments ?? []).join('、')
    form.excluded_text = (r.excluded_departments ?? []).join('、')
    form.workday_basis = r.workday_basis
    form.default_full_attendance_bonus = r.default_full_attendance_bonus
    form.late_mode = r.late_mode
    form.late_grace_minutes = r.late_grace_minutes ?? 5
    form.late_per_minute_amount = r.late_per_minute_amount ?? 1
    form.late_free_times = r.late_free_times
    form.late_amount = r.late_amount
    form.early_mode = r.early_mode
    form.early_grace_minutes = r.early_grace_minutes ?? 0
    form.early_per_minute_amount = r.early_per_minute_amount ?? 1
    form.early_free_times = r.early_free_times
    form.early_amount = r.early_amount
    form.missing_free_patches = r.missing_free_patches ?? 3
    form.missing_mode = r.missing_mode
    form.missing_amount = r.missing_amount
    form.absent_mode = r.absent_mode
    form.absent_multiplier = r.absent_multiplier
    form.absent_amount = r.absent_amount
    form.leave_mode = r.leave_mode
    form.monthly_free_rest_days = r.monthly_free_rest_days ?? 4
    form.leave_amount = r.leave_amount
    form.full_bonus_disqualifiers = [...(r.full_bonus_disqualifiers ?? [])]
    form.full_bonus_max_late = r.full_bonus_max_late
    form.full_bonus_max_early = r.full_bonus_max_early
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    loading.value = false
  }
}

async function save() {
  if (saving.value) return
  saving.value = true
  try {
    const splitDepts = (txt: string) =>
      txt
        .split(/[、,，;；\n]+/)
        .map(s => s.trim())
        .filter(Boolean)

    await api.saveDeductionRule({
      included_departments: splitDepts(form.included_text),
      excluded_departments: splitDepts(form.excluded_text),
      workday_basis: form.workday_basis,
      default_full_attendance_bonus: form.default_full_attendance_bonus,
      late_mode: form.late_mode,
      late_grace_minutes: form.late_grace_minutes,
      late_per_minute_amount: form.late_per_minute_amount,
      late_free_times: form.late_free_times,
      late_amount: form.late_amount,
      early_mode: form.early_mode,
      early_grace_minutes: form.early_grace_minutes,
      early_per_minute_amount: form.early_per_minute_amount,
      early_free_times: form.early_free_times,
      early_amount: form.early_amount,
      missing_free_patches: form.missing_free_patches,
      missing_mode: form.missing_mode,
      missing_amount: form.missing_amount,
      absent_mode: form.absent_mode,
      absent_multiplier: form.absent_multiplier,
      absent_amount: form.absent_amount,
      leave_mode: form.leave_mode,
      monthly_free_rest_days: form.monthly_free_rest_days,
      leave_amount: form.leave_amount,
      full_bonus_disqualifiers: form.full_bonus_disqualifiers,
      full_bonus_max_late: form.full_bonus_max_late,
      full_bonus_max_early: form.full_bonus_max_early,
    })
    ElMessage.success('已保存工厂部门范围与考勤扣款规则')
    emit('saved')
    emit('update:modelValue', false)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  open => {
    if (!open) return
    if (props.initialTab) activeTab.value = props.initialTab
    void loadRule()
  },
)
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    title="工厂考勤部门范围与扣款规则设置"
    :width="760"
    height="auto"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="loading" class="rule-loading">正在读取规则配置…</div>
    <ElTabs v-else v-model="activeTab">
      <ElTabPane label="考勤扣款与全勤规则" name="rules">
        <ElForm label-width="110px" size="small" class="rule-form">
          <ElFormItem label="月计薪天数">
            <ElSelect v-model="form.workday_basis" style="width: 280px">
              <ElOption label="按当月应出勤天数（自动扣休息日）" value="SCHEDULE" />
              <ElOption label="固定 26 天" value="FIXED_26" />
              <ElOption label="固定 21.75 天" value="FIXED_21_75" />
            </ElSelect>
          </ElFormItem>

          <ElFormItem label="默认全勤奖">
            <ElInputNumber v-model="form.default_full_attendance_bonus" :min="0" :step="50" :precision="2" />
            <span class="hint">元/月（员工薪资档案可单独覆盖）</span>
          </ElFormItem>

          <ElFormItem label="迟到扣款">
            <div class="inline-row">
              <ElSelect v-model="form.late_mode" style="width: 148px">
                <ElOption label="按分钟扣款" value="PER_MINUTE" />
                <ElOption label="暂不扣款" value="NONE" />
                <ElOption label="每次固定扣款" value="FIXED" />
                <ElOption label="超次后每次扣款" value="FREE_THEN_FIXED" />
              </ElSelect>
              <template v-if="form.late_mode === 'PER_MINUTE'">
                <ElInputNumber v-model="form.late_grace_minutes" :min="0" :max="60" style="width: 82px" />
                <span>分钟内免计，超出</span>
                <ElInputNumber v-model="form.late_per_minute_amount" :min="0" :step="0.5" :precision="2" style="width: 92px" />
                <span>元/分钟</span>
              </template>
              <template v-else-if="form.late_mode === 'FREE_THEN_FIXED'">
                <span>免扣</span>
                <ElInputNumber v-model="form.late_free_times" :min="0" :max="31" style="width: 82px" />
                <span>次，超出</span>
                <ElInputNumber v-model="form.late_amount" :min="0" :step="10" :precision="2" style="width: 100px" />
                <span>元/次</span>
              </template>
              <template v-else-if="form.late_mode === 'FIXED'">
                <ElInputNumber v-model="form.late_amount" :min="0" :step="10" :precision="2" style="width: 100px" />
                <span>元/次</span>
              </template>
            </div>
          </ElFormItem>

          <ElFormItem label="早退扣款">
            <div class="inline-row">
              <ElSelect v-model="form.early_mode" style="width: 148px">
                <ElOption label="按分钟扣款" value="PER_MINUTE" />
                <ElOption label="暂不扣款" value="NONE" />
                <ElOption label="每次固定扣款" value="FIXED" />
                <ElOption label="超次后每次扣款" value="FREE_THEN_FIXED" />
              </ElSelect>
              <template v-if="form.early_mode === 'PER_MINUTE'">
                <ElInputNumber v-model="form.early_grace_minutes" :min="0" :max="60" style="width: 82px" />
                <span>分钟内免计，超出</span>
                <ElInputNumber v-model="form.early_per_minute_amount" :min="0" :step="0.5" :precision="2" style="width: 92px" />
                <span>元/分钟</span>
              </template>
              <template v-else-if="form.early_mode === 'FREE_THEN_FIXED'">
                <span>免扣</span>
                <ElInputNumber v-model="form.early_free_times" :min="0" :max="31" style="width: 82px" />
                <span>次，超出</span>
                <ElInputNumber v-model="form.early_amount" :min="0" :step="10" :precision="2" style="width: 100px" />
                <span>元/次</span>
              </template>
              <template v-else-if="form.early_mode === 'FIXED'">
                <ElInputNumber v-model="form.early_amount" :min="0" :step="10" :precision="2" style="width: 100px" />
                <span>元/次</span>
              </template>
            </div>
          </ElFormItem>

          <ElFormItem label="缺卡与补卡">
            <div class="inline-row">
              <span>每月免费补卡</span>
              <ElInputNumber v-model="form.missing_free_patches" :min="0" :max="31" style="width: 82px" />
              <span>次，未补/超出：</span>
              <ElSelect v-model="form.missing_mode" style="width: 155px">
                <ElOption label="每次扣 0.5 天日薪" value="HALF_DAY" />
                <ElOption label="每次固定扣款" value="FIXED" />
                <ElOption label="暂不扣款" value="NONE" />
              </ElSelect>
              <template v-if="form.missing_mode === 'FIXED'">
                <ElInputNumber v-model="form.missing_amount" :min="0" :step="10" :precision="2" style="width: 100px" />
                <span>元/次</span>
              </template>
            </div>
          </ElFormItem>

          <ElFormItem label="旷工扣款">
            <div class="inline-row">
              <ElSelect v-model="form.absent_mode" style="width: 165px">
                <ElOption label="每天扣 N 倍日薪" value="MULTIPLIER" />
                <ElOption label="每天扣 1 倍日薪" value="DAILY_RATE" />
                <ElOption label="每天固定扣款" value="FIXED" />
                <ElOption label="暂不扣款" value="NONE" />
              </ElSelect>
              <template v-if="form.absent_mode === 'MULTIPLIER'">
                <ElInputNumber v-model="form.absent_multiplier" :min="0.5" :max="10" :step="0.5" :precision="2" style="width: 96px" />
                <span>倍日薪/天（默认 3 倍）</span>
              </template>
              <template v-if="form.absent_mode === 'FIXED'">
                <ElInputNumber v-model="form.absent_amount" :min="0" :step="50" :precision="2" style="width: 110px" />
                <span>元/天</span>
              </template>
            </div>
          </ElFormItem>

          <ElFormItem label="请假扣款">
            <div class="inline-row">
              <ElSelect v-model="form.leave_mode" style="width: 232px">
                <ElOption label="月内休息不扣，超出按日薪扣" value="OVER_REST_QUOTA" />
                <ElOption label="按请假天数折算日薪" value="DAILY_RATE" />
                <ElOption label="每天固定扣款" value="FIXED" />
                <ElOption label="暂不扣款" value="NONE" />
              </ElSelect>
              <template v-if="form.leave_mode === 'OVER_REST_QUOTA'">
                <span>月休额度</span>
                <ElInputNumber v-model="form.monthly_free_rest_days" :min="0" :max="15" style="width: 82px" />
                <span>天内不扣</span>
              </template>
              <template v-if="form.leave_mode === 'FIXED'">
                <ElInputNumber v-model="form.leave_amount" :min="0" :step="50" :precision="2" style="width: 110px" />
                <span>元/天</span>
              </template>
            </div>
          </ElFormItem>

          <ElFormItem label="取消全勤奖条件">
            <ElCheckboxGroup v-model="form.full_bonus_disqualifiers">
              <ElCheckbox value="ABSENT">有旷工</ElCheckbox>
              <ElCheckbox value="LEAVE">有请假</ElCheckbox>
              <ElCheckbox value="MISSING">有缺卡</ElCheckbox>
              <ElCheckbox value="LATE">有迟到</ElCheckbox>
              <ElCheckbox value="EARLY">有早退</ElCheckbox>
            </ElCheckboxGroup>
          </ElFormItem>

          <ElFormItem v-if="form.full_bonus_disqualifiers.includes('LATE') || form.full_bonus_disqualifiers.includes('EARLY')" label="全勤容忍次数">
            <div class="inline-row">
              <template v-if="form.full_bonus_disqualifiers.includes('LATE')">
                <span>迟到≤</span>
                <ElInputNumber v-model="form.full_bonus_max_late" :min="0" :max="10" style="width: 82px" />
                <span>次</span>
              </template>
              <template v-if="form.full_bonus_disqualifiers.includes('EARLY')">
                <span>早退≤</span>
                <ElInputNumber v-model="form.full_bonus_max_early" :min="0" :max="10" style="width: 82px" />
                <span>次</span>
              </template>
            </div>
          </ElFormItem>
        </ElForm>
      </ElTabPane>

      <ElTabPane label="工厂部门白名单" name="departments">
        <ElForm label-position="top" size="small">
          <ElFormItem label="纳入工厂考勤与发薪的部门（用顿号或逗号分隔）">
            <ElInput v-model="form.included_text" type="textarea" :rows="3" />
            <div class="hint-block">
              默认已包含：生产部、装配车间、缝纫车间、金工车间、剪裁、PMC、仓库、仓储部、计划跟单、外协、技术品质部、技术部、品质部、财务部、行政人事部、行政部、采购部。
            </div>
          </ElFormItem>
          <ElFormItem label="明确排除的非工厂部门（优先级高于白名单）">
            <ElInput v-model="form.excluded_text" type="textarea" :rows="2" />
            <div class="hint-block">
              默认已排除：超群业务部、业务部、中台、总经办、技术支持（外贸业务部及王丽晶、舒兴等不纳入统计；个别特殊人员可在「员工管理 → 工厂薪资档案」单人覆写）。
            </div>
          </ElFormItem>
        </ElForm>
      </ElTabPane>
    </ElTabs>

    <template #footer>
      <ElButton @click="emit('update:modelValue', false)">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">保存规则</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.rule-loading {
  padding: 28px 0;
  text-align: center;
  color: var(--erp-color-text-secondary);
}

.inline-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.hint {
  margin-left: 8px;
  font-size: 12px;
  color: var(--erp-color-text-secondary);
}

.hint-block {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--erp-color-text-secondary);
}
</style>
