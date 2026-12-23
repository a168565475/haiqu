<script setup lang="ts">
/** 列表上方的失败提示，带重试；没有内容时不占位置 */
withDefaults(defineProps<{ message: string; retryText?: string }>(), { retryText: '重试' });
const emit = defineEmits<{ retry: [] }>();
</script>

<template>
  <ElAlert v-if="message" :title="message" type="error" :closable="false" show-icon>
    <ElButton link type="primary" @click="emit('retry')">{{ retryText }}</ElButton>
  </ElAlert>
</template>
