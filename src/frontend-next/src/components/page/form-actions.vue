<script setup lang="ts">
/** 表单底部操作栏：固定在页面底部，提交中禁止重复点击 */
withDefaults(defineProps<{ submitText?: string; submitting?: boolean; disabled?: boolean }>(), {
  submitText: '保存',
  submitting: false,
  disabled: false
});
const emit = defineEmits<{ submit: []; cancel: [] }>();
defineSlots<{ default?: () => unknown }>();
</script>

<template>
  <footer
    class="sticky bottom-0 z-10 flex items-center justify-end gap-8px border-t-1 border-line border-solid bg-surface px-16px py-8px"
  >
    <slot />
    <ElButton :disabled="submitting" @click="emit('cancel')">取消</ElButton>
    <ElButton type="primary" :loading="submitting" :disabled="disabled" @click="emit('submit')">
      {{ submitText }}
    </ElButton>
  </footer>
</template>
