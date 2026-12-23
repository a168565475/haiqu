<script setup lang="ts">
import { ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/attendance';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FilterField from '@/components/list/filter-field.vue';
import type { EmployeePayrollProfileRow } from '@/types/attendance';
import { shanghaiDate } from '../../attendancePresentation';

/** 办理离职，默认同时禁用企业微信账号 */
const props = defineProps<{ target: EmployeePayrollProfileRow | null }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();

const leaveDate = ref(shanghaiDate());
const syncLeaveToWeCom = ref(true);
const saving = ref(false);
const error = ref('');

watch(open, shown => {
  if (!shown) return;
  leaveDate.value = props.target?.left_at || shanghaiDate();
  syncLeaveToWeCom.value = true;
  error.value = '';
});

async function confirmLeave() {
  const { target } = props;
  if (!target || saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const result = await api.updateEmployeeEmploymentStatus(target.employee_id, {
      action: 'LEAVE',
      left_at: leaveDate.value || shanghaiDate(),
      sync_to_wecom: syncLeaveToWeCom.value
    });
    const sync = result.wecom_sync;
    const note = sync?.message ? `；${sync.message}` : '';
    if (sync && !sync.synced && !sync.skipped) ElMessage.warning(`已在 ERP 办理离职${note}`);
    else ElMessage.success(`已为「${target.display_name}」办理离职${note}`);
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
  <AppWindowDialog v-model="open" :title="`办理离职 · ${target?.display_name || ''}`" :width="460">
    <div class="grid gap-14px">
      <p class="text-secondary">
        离职日之后，企业微信未打卡记录
        <strong class="text-danger">不再计入旷工</strong>
        。从次月起，考勤月表和工资表不再显示该员工，历史记录保留。
      </p>
      <FilterField label="离职日期（最后工作日）">
        <ElDatePicker
          v-model="leaveDate"
          class="!w-160px"
          type="date"
          value-format="YYYY-MM-DD"
          aria-label="离职日期"
          :clearable="false"
        />
      </FilterField>
      <ElCheckbox v-model="syncLeaveToWeCom">同步禁用企业微信账号（停止打卡与登录）</ElCheckbox>
      <ElAlert v-if="error" type="error" :title="error" show-icon :closable="false" />
    </div>
    <template #footer>
      <ElButton @click="open = false">取消</ElButton>
      <ElButton type="danger" :loading="saving" @click="confirmLeave">确认离职</ElButton>
    </template>
  </AppWindowDialog>
</template>
