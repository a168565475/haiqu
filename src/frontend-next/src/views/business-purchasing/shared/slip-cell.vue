<script setup lang="ts">
/** 单据上的一格；wide 占一整行，fill 是要填的（里面放输入框） */
defineProps<{ label: string; wide?: boolean; fill?: boolean; required?: boolean }>();
</script>

<template>
  <span class="name">
    {{ label }}
    <i v-if="required" aria-hidden="true">*</i>
  </span>
  <div class="value" :class="{ 'is-wide': wide, 'is-fill': fill }"><slot /></div>
</template>

<style scoped lang="scss">
.name,
.value {
  display: flex;
  min-height: 38px;
  align-items: center;
  padding: 7px 10px;
  border: solid var(--line);
  border-width: 0 1px 1px 0;
}

.name {
  color: var(--erp-color-text-secondary);

  i {
    margin-left: 2px;
    color: var(--erp-color-danger);
    font-style: normal;
  }
}

.value {
  flex-wrap: wrap;
  gap: 2px 12px;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.is-wide {
  grid-column: span 3;
}

// 要填的格子整格都是输入框：淡底，点进去才亮边，不在格子里再画一个框
.is-fill {
  padding: 0;
  background: var(--erp-color-subtle);

  &:focus-within {
    outline: 2px solid var(--erp-color-focus);
    outline-offset: -2px;
  }

  :deep(.el-input),
  :deep(.el-date-editor),
  :deep(.el-select),
  :deep(.el-textarea) {
    width: 100%;
  }

  :deep(.el-input__wrapper),
  :deep(.el-select__wrapper),
  :deep(.el-textarea__inner) {
    padding-inline: 10px !important;
    border-radius: 0 !important;
    background: transparent !important;
    box-shadow: none !important;
    outline: none !important;
  }

  :deep(.el-textarea__inner) {
    padding-block: 7px;
    line-height: 22px;
    resize: none;
  }
}
</style>
