<script setup lang="ts">
import { onMounted } from 'vue';
import { Plus, Search } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListTable from '@/components/list/list-table.vue';
import RowActions from '@/components/list/row-actions.vue';
import type { RowAction } from '@/components/list/row-action';
import StatusTag from '@/components/list/status-tag.vue';
import type { WorkshopEmployee } from '@/types/workshopConfig';
import { useEmployeeRoster } from './use-employee-roster';
import type { RosterView } from './use-employee-roster';

type ActionKey = 'edit' | 'remove' | 'restore' | 'resume';

defineOptions({ name: 'WorkshopEmployeeRoster' });
/** 报工页里打开时只管当前车间 */
const props = defineProps<{ lockedWorkshop?: string }>();

const roster = useEmployeeRoster(props.lockedWorkshop);
const { canView, canChange, canAdd, view, keyword, workshop, workshops, editableWorkshops } = roster;
const { rows, page, pageSize, total, loading, error, busy, addForm, editForm } = roster;

function actionsFor(row: WorkshopEmployee): Array<RowAction<ActionKey>> {
  if (!row.can_edit) return [];
  if (row.roster_hidden) return [{ key: 'restore', label: '恢复', disabled: busy.value }];
  const actions: Array<RowAction<ActionKey>> = [
    { key: 'edit', label: row.position ? '编辑' : '设置岗位', disabled: busy.value }
  ];
  if (row.workshop) actions.push({ key: 'remove', label: '移除', disabled: busy.value });
  if (row.status === 'LEFT') actions.push({ key: 'resume', label: '恢复任职', disabled: busy.value });
  return actions;
}

function handle(key: ActionKey, row: WorkshopEmployee) {
  if (key === 'edit') roster.openEdit(row);
  else if (key === 'resume') roster.resume(row);
  else roster.changeRoster(row, key === 'remove');
}

function changePage(value: number) {
  page.value = value;
  roster.load();
}

function changePageSize(value: number) {
  pageSize.value = value;
  roster.search();
}

onMounted(roster.start);
</script>

<template>
  <section class="h-full min-h-0 flex-col" aria-label="车间员工名单">
    <p v-if="!canView" class="p-20px text-secondary">无权查看车间员工，请联系管理员。</p>
    <template v-else>
      <form class="flex-y-center flex-wrap gap-12px px-20px py-16px" @submit.prevent="roster.search">
        <ElRadioGroup
          :model-value="view"
          aria-label="名单范围"
          @update:model-value="roster.changeView($event as RosterView)"
        >
          <ElRadioButton value="SHOWN">车间员工</ElRadioButton>
          <ElRadioButton value="REMOVED">已移除</ElRadioButton>
        </ElRadioGroup>
        <ElSelect
          v-if="!lockedWorkshop && workshops.length > 1"
          v-model="workshop"
          class="w-144px!"
          clearable
          placeholder="全部车间"
          aria-label="车间"
          @change="roster.search"
        >
          <ElOption v-for="item in workshops" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
        <ElInput
          v-model="keyword"
          class="w-200px!"
          clearable
          :prefix-icon="Search"
          placeholder="搜姓名或岗位"
          aria-label="搜索员工"
          @clear="roster.search"
        />
        <ElButton native-type="submit">查询</ElButton>
        <ElButton v-if="canAdd" class="ml-auto!" type="primary" :icon="Plus" @click="roster.openAdd">添加员工</ElButton>
      </form>

      <ListTable
        :rows="rows"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="error"
        error-title="员工名单没有加载出来"
        aria-label="车间员工"
        @retry="roster.start"
        @update:page="changePage"
        @update:page-size="changePageSize"
      >
        <ElTableColumn label="姓名" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.employee_name || row.name }}</template>
        </ElTableColumn>
        <ElTableColumn v-if="!lockedWorkshop" label="车间" min-width="110">
          <template #default="{ row }">
            {{ row.workshop ? row.workshop_name : row.role_workshop_name || '未安排' }}
          </template>
        </ElTableColumn>
        <ElTableColumn label="岗位" min-width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.position">{{ row.position }}</span>
            <StatusTag v-else tone="waiting" label="待设置" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="部门" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.is_local ? '本车间添加' : row.department }}</template>
        </ElTableColumn>
        <ElTableColumn label="主管" width="80">
          <template #default="{ row }">{{ row.is_supervisor ? '是' : '否' }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="100">
          <template #default="{ row }">
            <StatusTag v-if="!row.workshop" tone="waiting" label="未安排" />
            <StatusTag v-else-if="row.roster_hidden" tone="neutral" label="已移除" />
            <StatusTag v-else-if="row.status === 'LEFT'" tone="neutral" label="已离岗" />
            <StatusTag v-else tone="done" label="任职中" />
          </template>
        </ElTableColumn>
        <ElTableColumn v-if="canChange" label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <RowActions :label="`${row.name}的操作`" :actions="actionsFor(row)" @select="handle($event, row)" />
          </template>
        </ElTableColumn>
        <template #empty>
          <span class="text-secondary">{{ view === 'REMOVED' ? '没有移除过的员工' : '没有符合条件的员工' }}</span>
        </template>
      </ListTable>
    </template>

    <AppWindowDialog v-model="addForm.visible" title="添加员工" :width="420" :height="300" destroy-on-close>
      <ElForm label-position="top" @submit.prevent="roster.saveAdd">
        <ElFormItem v-if="editableWorkshops.length > 1" label="车间" required>
          <ElSelect v-model="addForm.workshop" placeholder="请选择车间" aria-label="添加到车间">
            <ElOption v-for="item in editableWorkshops" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="姓名" required :error="addForm.error">
          <ElInput v-model="addForm.name" maxlength="50" autocomplete="off" aria-label="姓名" autofocus />
        </ElFormItem>
        <p class="text-13px text-secondary">给不用企业微信的人用，只在本车间显示。</p>
      </ElForm>
      <template #footer>
        <ElButton :disabled="busy" @click="addForm.visible = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="roster.saveAdd">确认添加</ElButton>
      </template>
    </AppWindowDialog>

    <AppWindowDialog
      v-model="editForm.visible"
      :title="`编辑 ${editForm.employee?.name ?? ''}`"
      :width="420"
      :height="380"
      destroy-on-close
    >
      <ElForm v-if="editForm.employee" label-position="top" @submit.prevent="roster.saveEdit">
        <ElFormItem label="车间" required>
          <span v-if="editForm.employee.is_local || editForm.employee.role_workshop">
            {{ editForm.employee.is_local ? editForm.employee.workshop_name : editForm.employee.role_workshop_name }}
          </span>
          <ElSelect v-else v-model="editForm.workshop" placeholder="请选择车间" aria-label="编辑车间">
            <ElOption v-for="item in editableWorkshops" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="岗位" required :error="editForm.error">
          <ElInput v-model="editForm.position" maxlength="100" aria-label="岗位" />
        </ElFormItem>
        <ElCheckbox v-model="editForm.isSupervisor">是主管</ElCheckbox>
      </ElForm>
      <template #footer>
        <ElButton :disabled="busy" @click="editForm.visible = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="roster.saveEdit">保存</ElButton>
      </template>
    </AppWindowDialog>
  </section>
</template>
