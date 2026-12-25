<script setup lang="ts" generic="Key extends string">
import { computed } from 'vue';
import { ArrowDown } from '@element-plus/icons-vue';
import type { RowAction } from './row-action';

/** 表格操作列：一两个操作直接放按钮，再多的收进「更多」。没有权限的操作直接不传 */
const props = defineProps<{
  label: string;
  actions: Array<RowAction<Key>>;
  /** 表单里的窄表格：全部收进「选择」 */
  menuOnly?: boolean;
}>();
const emit = defineEmits<{ select: [key: Key] }>();

const buttonCount = computed(() => {
  if (props.menuOnly) return 0;
  if (props.actions.some(action => action.inMenu)) return 1;
  return props.actions.length > 2 ? 1 : props.actions.length;
});
const buttons = computed(() => props.actions.slice(0, buttonCount.value));
const menu = computed(() => props.actions.slice(buttonCount.value));

function buttonType(action: RowAction<Key>, index: number) {
  if (action.danger) return 'danger';
  return index === 0 ? 'primary' : undefined;
}
</script>

<template>
  <div class="inline-flex items-center gap-8px whitespace-nowrap">
    <ElButton
      v-for="(action, index) in buttons"
      :key="action.key"
      size="small"
      plain
      :type="buttonType(action, index)"
      :disabled="action.disabled"
      :title="action.title"
      :data-action="action.key"
      @click="emit('select', action.key)"
    >
      {{ action.label }}
    </ElButton>
    <ElDropdown
      v-if="menu.length"
      :persistent="false"
      trigger="click"
      placement="bottom-end"
      @command="emit('select', $event)"
    >
      <button type="button" class="row-actions" :aria-label="label">
        {{ menuOnly ? '选择' : '更多' }}
        <ElIcon :size="12"><ArrowDown /></ElIcon>
      </button>
      <template #dropdown>
        <ElDropdownMenu>
          <ElDropdownItem
            v-for="(action, index) in menu"
            :key="action.key"
            :command="action.key"
            :disabled="action.disabled"
            :divided="action.divided && index > 0"
            :title="action.title"
            :class="{ 'is-danger': action.danger }"
          >
            {{ action.label }}
          </ElDropdownItem>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
  </div>
</template>

<style scoped lang="scss">
.row-actions {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 2px;
  height: 24px;
  padding: 0 4px;
  border-radius: var(--erp-radius-tag);
  color: var(--erp-color-selected-text);
  background: transparent;
  font-size: 12px;

  &:hover {
    background: var(--erp-color-selected);
  }
}
</style>
