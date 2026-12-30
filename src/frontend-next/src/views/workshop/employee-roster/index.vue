<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue';
import { Guide, Plus, Search } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { onGuideRequest } from '@/components/guide/guide-request';
import type { WorkshopEmployee } from '@/types/workshopConfig';
import { useEmployeeRoster } from './use-employee-roster';
import type { RosterView } from './use-employee-roster';

defineOptions({ name: 'WorkshopEmployeeRoster' });
/** 报工页里打开时只管当前车间 */
const props = defineProps<{
  lockedWorkshop?: string;
  /** 只知道车间名称时用这个，作用一样 */
  workshopName?: string;
}>();
/** 点了引导才加载 */
const RosterGuide = defineAsyncComponent(() => import('./roster-guide.vue'));

const locked = Boolean(props.lockedWorkshop || props.workshopName);
const roster = useEmployeeRoster(props.lockedWorkshop, props.workshopName);
const { canView, canChange, canAdd, view, keyword, workshop, workshops, editableWorkshops } = roster;
const { rows, groups, work, loading, error, busy, addForm, addNames, editForm } = roster;
const guiding = ref(false);
onGuideRequest(
  () => (canAdd.value && !locked ? ['roster'] : []),
  () => {
    guiding.value = true;
  }
);

const nameOf = (row: WorkshopEmployee) => row.employee_name || row.name;
const canOpen = (row: WorkshopEmployee) => canChange.value && row.can_edit;
const openLabel = (row: WorkshopEmployee) => {
  if (row.roster_hidden) return `恢复${nameOf(row)}`;
  return `修改${nameOf(row)}的岗位`;
};

/** 点卡片改岗位；已移除的人点了就恢复 */
function openCard(row: WorkshopEmployee) {
  if (busy.value) return;
  if (row.roster_hidden) roster.changeRoster(row, false);
  else roster.openEdit(row);
}

/** 手上的活太多时只写前两样 */
function workText(row: WorkshopEmployee) {
  const items = work.value[row.id] ?? [];
  return items.length > 2 ? `${items.slice(0, 2).join('、')} 等 ${items.length} 样` : items.join('、');
}
const showsWork = computed(() => Object.keys(work.value).length > 0);

onMounted(roster.start);
</script>

<template>
  <section class="h-full min-h-0 flex-col" aria-label="车间员工名单">
    <p v-if="!canView" class="p-20px text-secondary">无权查看车间员工，请联系管理员。</p>
    <template v-else>
      <form class="flex-y-center shrink-0 flex-wrap gap-12px px-20px py-16px" @submit.prevent="roster.search">
        <ElRadioGroup
          :model-value="view"
          aria-label="名单范围"
          @update:model-value="roster.changeView($event as RosterView)"
        >
          <ElRadioButton value="SHOWN">车间员工</ElRadioButton>
          <ElRadioButton value="REMOVED">已移除</ElRadioButton>
        </ElRadioGroup>
        <ElSelect
          v-if="!locked && workshops.length > 1"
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
        <template v-if="canAdd">
          <ElButton v-if="!guiding" class="ml-auto!" :icon="Guide" @click="guiding = true">教我加人、设岗位</ElButton>
          <ElButton
            :class="{ 'ml-auto!': guiding }"
            type="primary"
            :icon="Plus"
            data-testid="roster-add"
            @click="roster.openAdd"
          >
            添加员工
          </ElButton>
        </template>
      </form>

      <div v-loading="loading" class="min-h-0 flex-1 overflow-auto px-20px pb-20px">
        <div v-if="error" class="flex-y-center gap-8px" role="alert">
          {{ error }}
          <ElButton @click="roster.start">重试</ElButton>
        </div>
        <p v-else-if="!loading && !rows.length" class="py-24px text-secondary">
          {{ view === 'REMOVED' ? '没有移除过的员工' : '没有符合条件的员工' }}
        </p>
        <section v-for="group in groups" :key="group.name" class="mb-20px" :aria-label="group.name">
          <h2 class="mb-8px text-15px font-600">
            {{ group.name }}
            <span class="text-13px text-secondary font-400">{{ group.people.length }} 人</span>
          </h2>
          <ul class="people">
            <li v-for="row in group.people" :key="row.id">
              <component
                :is="canOpen(row) ? 'button' : 'div'"
                class="person"
                :type="canOpen(row) ? 'button' : undefined"
                :aria-label="canOpen(row) ? openLabel(row) : undefined"
                :data-unset="!row.position && canOpen(row) ? '' : undefined"
                data-testid="roster-card"
                @click="canOpen(row) && openCard(row)"
              >
                <span class="flex-y-center gap-6px">
                  <strong class="min-w-0 truncate text-15px font-600">{{ nameOf(row) }}</strong>
                  <span v-if="row.is_supervisor" class="supervisor">主管</span>
                </span>
                <span v-if="row.position" class="truncate">{{ row.position }}</span>
                <span v-else class="unset">岗位没设置</span>
                <span v-if="row.roster_hidden" class="note">已移除，点一下恢复</span>
                <span v-else-if="row.status === 'LEFT'" class="note">已离岗</span>
                <span v-else-if="workText(row)" class="note" :title="work[row.id]?.join('、')">
                  {{ workText(row) }}
                </span>
                <span v-else-if="showsWork && row.workshop" class="note">没派工</span>
                <span v-if="row.is_local" class="note">本车间添加</span>
              </component>
            </li>
          </ul>
        </section>
      </div>
    </template>

    <AppWindowDialog
      v-model="addForm.visible"
      class="roster-add-dialog"
      title="添加员工"
      :width="440"
      :height="400"
      destroy-on-close
    >
      <ElForm label-position="top" @submit.prevent="roster.saveAdd">
        <ElFormItem v-if="editableWorkshops.length > 1" label="车间" required>
          <ElSelect
            v-model="addForm.workshop"
            placeholder="请选择车间"
            aria-label="添加到车间"
            data-testid="roster-add-workshop"
          >
            <ElOption v-for="item in editableWorkshops" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="姓名，一行写一个人" required :error="addForm.error">
          <ElInput
            v-model="addForm.names"
            type="textarea"
            :rows="5"
            aria-label="姓名"
            data-testid="roster-names"
            autofocus
          />
        </ElFormItem>
        <p class="text-13px text-secondary">给不用企业微信的人用，只在本车间显示。</p>
      </ElForm>
      <template #footer>
        <ElButton :disabled="busy" @click="addForm.visible = false">取消</ElButton>
        <ElButton type="primary" data-testid="roster-add-save" :loading="busy" @click="roster.saveAdd">
          {{ addNames.length > 1 ? `添加 ${addNames.length} 人` : '确认添加' }}
        </ElButton>
      </template>
    </AppWindowDialog>

    <AppWindowDialog
      v-model="editForm.visible"
      class="roster-edit-dialog"
      :title="`编辑 ${editForm.employee?.name ?? ''}`"
      :width="440"
      :height="380"
      destroy-on-close
    >
      <ElForm v-if="editForm.employee" label-position="top" @submit.prevent="roster.saveEdit">
        <ElFormItem label="车间" required>
          <span v-if="editForm.employee.is_local || editForm.employee.role_workshop">
            {{ editForm.employee.is_local ? editForm.employee.workshop_name : editForm.employee.role_workshop_name }}
          </span>
          <ElSelect
            v-else
            v-model="editForm.workshop"
            placeholder="请选择车间"
            aria-label="编辑车间"
            data-testid="roster-edit-workshop"
          >
            <ElOption v-for="item in editableWorkshops" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="岗位" required :error="editForm.error">
          <ElInput v-model="editForm.position" maxlength="100" aria-label="岗位" data-testid="roster-position" />
        </ElFormItem>
        <ElCheckbox v-model="editForm.isSupervisor">是主管</ElCheckbox>
      </ElForm>
      <template #footer>
        <div v-if="editForm.employee" class="flex-y-center">
          <ElButton
            v-if="editForm.employee.workshop"
            type="danger"
            plain
            :disabled="busy"
            @click="roster.changeRoster(editForm.employee, true)"
          >
            移除
          </ElButton>
          <ElButton
            v-if="editForm.employee.status === 'LEFT'"
            :disabled="busy"
            @click="roster.resume(editForm.employee)"
          >
            恢复任职
          </ElButton>
          <ElButton class="ml-auto!" :disabled="busy" @click="editForm.visible = false">取消</ElButton>
          <ElButton type="primary" data-testid="roster-edit-save" :loading="busy" @click="roster.saveEdit">
            保存
          </ElButton>
        </div>
      </template>
    </AppWindowDialog>
    <RosterGuide v-if="guiding" :roster="roster" @close="guiding = false" />
  </section>
</template>

<style scoped lang="scss">
.people {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 10px;
}

.person {
  display: flex;
  width: 100%;
  height: 100%;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
  font: inherit;
  line-height: 22px;
  text-align: left;
}

button.person {
  cursor: pointer;

  &:hover {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-brand);
    outline-offset: 1px;
  }
}

.supervisor {
  flex: none;
  padding: 0 6px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-selected-text);
  background: var(--erp-color-selected);
  font-size: 12px;
  line-height: 18px;
}

.unset {
  color: var(--erp-color-danger);
}

.note {
  display: -webkit-box;
  overflow: hidden;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
</style>
