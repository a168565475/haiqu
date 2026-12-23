<script setup lang="ts">
import { ref, useTemplateRef, watch } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { EmployeePayrollProfileRow } from '@/types/attendance';
import AttendanceDeductionRuleDialog from '../AttendanceDeductionRuleDialog.vue';
import DepartmentLayout from '../components/department-layout.vue';
import SheetFrame from '../components/sheet-frame.vue';
import { useRowWindow } from '../components/use-row-window';
import LeaveDialog from './modules/leave-dialog.vue';
import ProfileRow from './modules/profile-row.vue';
import SocialSecurityDialog from './modules/social-security/social-security-dialog.vue';
import { useProfiles } from './use-profiles';
import type { ProfileScope } from './use-profiles';

const {
  canView,
  canManage,
  scope,
  department,
  keyword,
  appliedSearch,
  data,
  drafts,
  loading,
  saving,
  departmentOptions,
  activeLabel,
  visibleRows,
  dirtyCount,
  loadProfiles,
  edit,
  applySearch,
  resetSearch,
  changeScope,
  saveAllDirty,
  reinstateEmployee
} = useProfiles();

const scopes = [
  { key: 'factory', label: '工厂发薪' },
  { key: 'non_factory', label: '非发薪 / 外贸' },
  { key: 'all', label: '全部在职' },
  { key: 'left', label: '已离职' }
] as const;

const sheet = useTemplateRef<InstanceType<typeof SheetFrame>>('sheet');
const { focusedId, showEditors, backToTop } = useRowWindow(() => sheet.value?.scroller, 44);
watch([department, appliedSearch, scope], backToTop);

useUnsavedChanges(
  () => Object.entries(drafts.value).filter(([, draft]) => draft.dirty),
  () => Boolean(data.value)
);

const ruleDialog = ref(false);
const ssDialog = ref(false);
const leaveDialog = ref(false);
const leaveTarget = ref<EmployeePayrollProfileRow | null>(null);

function openLeaveDialog(row: EmployeePayrollProfileRow) {
  leaveTarget.value = row;
  leaveDialog.value = true;
}
</script>

<template>
  <p v-if="!canView" class="text-danger" role="alert">当前账号无权查看薪资档案。</p>
  <ListPage v-else title="薪资档案">
    <template #filters>
      <ListFilters label="筛选薪资档案" @search="applySearch" @reset="resetSearch">
        <ListSearch v-model="keyword" label="搜索薪资档案" placeholder="姓名、编码、部门或车间" @search="applySearch" />
        <span class="text-secondary">外贸、中台及不打卡人员默认不纳入工厂发薪。发薪设置不影响 ERP 权限。</span>
      </ListFilters>
    </template>
    <template v-if="canManage" #actions>
      <ElButton @click="ssDialog = true">社保与个税</ElButton>
      <ElButton class="!ml-0" @click="ruleDialog = true">扣款与部门规则</ElButton>
      <ElButton class="!ml-0" type="primary" :loading="saving" :disabled="dirtyCount === 0" @click="saveAllDirty">
        保存全部修改{{ dirtyCount > 0 ? ` (${dirtyCount})` : '' }}
      </ElButton>
    </template>
    <template #notice>
      <div class="flex flex-wrap items-center gap-x-16px gap-y-6px">
        <ElRadioGroup
          :model-value="scope"
          aria-label="发薪范围"
          @update:model-value="changeScope($event as ProfileScope)"
        >
          <ElRadioButton v-for="item in scopes" :key="item.key" :value="item.key">
            {{ item.label }}{{ data ? ` ${data.counts[item.key]}` : '' }}
          </ElRadioButton>
        </ElRadioGroup>
        <span v-if="data" class="text-secondary">
          全勤奖留空时按全厂标准 {{ data.default_full_attendance_bonus }} 元/月计算
        </span>
      </div>
    </template>

    <DepartmentLayout v-model="department" :options="departmentOptions">
      <SheetFrame ref="sheet" class="profile-sheet" label="工厂薪资档案" :busy="loading">
        <colgroup>
          <col class="w-104px" />
          <col class="w-104px" />
          <col class="w-116px" />
          <col class="w-112px" />
          <col class="w-128px" />
          <col class="w-112px" />
          <col class="w-148px" />
          <col />
          <col v-if="canManage" class="w-92px" />
        </colgroup>
        <thead>
          <tr>
            <th class="is-name">姓名</th>
            <th>纳入工厂发薪</th>
            <th>计薪方式</th>
            <th>基础工资（元）</th>
            <th>全勤奖标准（元）</th>
            <th>个人社保（元）</th>
            <th>专项附加扣除（元/月）</th>
            <th>发薪备注</th>
            <th v-if="canManage" class="is-end">状态操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading || !visibleRows.length">
            <td class="empty" :colspan="canManage ? 9 : 8" role="status">
              {{ loading ? '正在加载员工薪资档案…' : `${activeLabel || '当前筛选下'}暂无员工记录。` }}
            </td>
          </tr>
          <template v-for="(row, index) in loading ? [] : visibleRows" :key="row.employee_id">
            <ProfileRow
              v-if="drafts[row.employee_id]"
              :row="row"
              :draft="drafts[row.employee_id]!"
              :show-editors="showEditors(index, row.employee_id)"
              :can-manage="canManage"
              :left="scope === 'left'"
              @focusin="focusedId = row.employee_id"
              @focusout="focusedId = ''"
              @edit="edit(row.employee_id, $event)"
              @leave="openLeaveDialog(row)"
              @reinstate="reinstateEmployee(row)"
            />
          </template>
        </tbody>
      </SheetFrame>
    </DepartmentLayout>

    <template v-if="canManage">
      <LeaveDialog v-model="leaveDialog" :target="leaveTarget" @saved="loadProfiles" />
      <AttendanceDeductionRuleDialog v-model="ruleDialog" @saved="loadProfiles" />
      <SocialSecurityDialog v-model="ssDialog" @saved="loadProfiles" />
    </template>
  </ListPage>
</template>

<style scoped lang="scss">
.profile-sheet {
  :deep(table) {
    min-width: 1020px;
    table-layout: fixed;
  }

  .empty {
    padding: 48px 16px;
    color: var(--erp-color-text-secondary);
    text-align: center;
  }
}
</style>
