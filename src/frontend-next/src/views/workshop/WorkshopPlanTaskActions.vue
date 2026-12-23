<script setup lang="ts">
import { onDeactivated, ref } from 'vue'
import type { DropdownInstance } from 'element-plus'
import ActionSelectButton from '@/components/common/ActionSelectButton.vue'
import type { ScheduleItem } from '@/types/productionScheduling'
import type { WorkshopPlanAction, WorkshopPlanTask } from './workshopPlanTasks'

const props = defineProps<{ task: WorkshopPlanTask; actions: WorkshopPlanAction[]; ready: boolean }>()
const dropdown = ref<DropdownInstance>()
const menuVisible = ref(false)
const selectedLabel = ref('')

function setMenuVisible(visible: boolean) {
  menuVisible.value = visible
  if (!visible) selectedLabel.value = ''
}

onDeactivated(() => {
  if (menuVisible.value) {
    dropdown.value?.handleClose()
    setMenuVisible(false)
  }
})

function choose(action: WorkshopPlanAction, member?: ScheduleItem) {
  if (action.reason || action.members?.length === 0) return
  if (!member && action.members && action.members.length > 1) {
    selectedLabel.value = action.label
    return
  }
  dropdown.value?.handleClose()
  action.run(member ?? action.members?.[0] ?? props.task.members[0]!)
}
</script>

<template>
  <div class="plan-row-actions" :data-task-number="task.taskNumber" :data-ready="ready">
    <ElDropdown ref="dropdown" trigger="click" placement="bottom" :hide-on-click="false" @visible-change="setMenuVisible">
      <ActionSelectButton :aria-label="`选择 ${task.taskNumber} 的操作`" />
      <template #dropdown>
        <ElDropdownMenu class="plan-action-menu">
          <template v-if="selectedLabel">
            <ElDropdownItem @click="selectedLabel = ''">返回操作</ElDropdownItem>
            <template v-for="action in actions" :key="action.label">
              <template v-if="action.label === selectedLabel">
                <ElDropdownItem v-for="row in action.members" :key="row.id" @click="choose(action, row)">
                  <template v-if="action.memberLabel">{{ action.memberLabel(row) }}</template>
                  <template v-else>{{ row.product.product_name }} · {{ [row.product.color_name, row.product.material, row.product.specification_display || row.product.specification].filter(Boolean).join(' / ') }} · {{ row.planned_quantity.toLocaleString('zh-CN') }} {{ row.unit_name }}</template>
                </ElDropdownItem>
              </template>
            </template>
          </template>
          <template v-else>
            <ElDropdownItem v-for="action in actions" :key="action.label" :disabled="!!action.reason || action.members?.length === 0"
              :title="action.reason" :data-testid="action.testId" @click="choose(action)">{{ action.label }}</ElDropdownItem>
            <ElDropdownItem v-if="actions.length === 0" disabled>暂无可用操作</ElDropdownItem>
          </template>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
    <Teleport to="body">
      <div v-if="menuVisible" class="plan-action-backdrop" aria-hidden="true" @click="dropdown?.handleClose()" />
    </Teleport>
  </div>
</template>

<style scoped>
.plan-action-menu :deep(.el-dropdown-menu__item) {
  justify-content: center;
  text-align: center;
}

.plan-action-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--el-index-popper);
  background: color-mix(in srgb, var(--erp-overlay-scrim-color) 16%, transparent);
}
</style>
