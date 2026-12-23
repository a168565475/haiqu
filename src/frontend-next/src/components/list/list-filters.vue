<script setup lang="ts">
import { ref, watch } from 'vue';
import { ArrowDown, RefreshLeft, Search } from '@element-plus/icons-vue';

/** 统一搜索区：常用条件直接放，其余放「更多筛选」 */
const props = defineProps<{
  label: string;
  /** 「更多筛选」里已填写的条件数 */
  moreCount?: number;
}>();
const emit = defineEmits<{ search: []; reset: []; openMore: [] }>();
defineSlots<{
  default: () => unknown;
  more?: () => unknown;
  /** 「更多筛选」底部按钮，close 收起浮层 */
  moreFooter?: (scope: { close: () => void }) => unknown;
}>();

const moreVisible = ref(false);
watch(moreVisible, visible => {
  if (visible) emit('openMore');
});

function close() {
  moreVisible.value = false;
}
</script>

<template>
  <form class="list-filters" :aria-label="label" @submit.prevent="emit('search')">
    <slot />
    <ElPopover
      v-if="$slots.more"
      v-model:visible="moreVisible"
      placement="bottom-start"
      trigger="click"
      :width="720"
      popper-class="list-filters-popper"
    >
      <template #reference>
        <ElButton :class="{ 'is-filtered': props.moreCount }">
          更多筛选{{ props.moreCount ? `（${props.moreCount}）` : '' }}
          <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
        </ElButton>
      </template>
      <div class="grid grid-cols-2 gap-x-16px gap-y-12px p-4px"><slot name="more" /></div>
      <footer class="mt-12px flex justify-end gap-8px p-4px"><slot name="moreFooter" :close="close" /></footer>
    </ElPopover>
    <div class="ml-auto flex gap-12px">
      <ElButton :icon="RefreshLeft" data-list-reset @click="emit('reset')">重置</ElButton>
      <ElButton type="primary" plain native-type="submit" :icon="Search" data-list-search>查询</ElButton>
    </div>
  </form>
</template>

<style scoped lang="scss">
.list-filters {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 16px 20px;

  :deep(> .el-select) {
    width: 144px;
  }

  :deep(> .list-search) {
    width: 224px;
  }

  .is-filtered {
    border-color: var(--erp-color-brand);
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
  }
}
</style>
