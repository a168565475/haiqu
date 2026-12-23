<script setup lang="ts">
/** 详情和表单页的加载中与加载失败 */
defineProps<{ loading: boolean; error: string; errorTitle: string }>();
const emit = defineEmits<{ retry: [] }>();
defineSlots<{ default: () => unknown; actions?: () => unknown }>();
</script>

<template>
  <div v-if="error" class="h-full flex-col-center gap-12px p-24px" role="alert">
    <strong class="text-15px font-600">{{ errorTitle }}</strong>
    <p class="text-secondary">{{ error }}</p>
    <div class="flex gap-8px">
      <ElButton type="primary" @click="emit('retry')">重新加载</ElButton>
      <slot name="actions" />
    </div>
  </div>
  <div v-else v-loading="loading" class="h-full min-h-0" :aria-busy="loading"><slot /></div>
</template>
