<script setup lang="ts">
/** 区块内的加载中、报错重试和空数据 */
defineProps<{ error?: string; loading?: boolean; text?: string }>();
const emit = defineEmits<{ retry: [] }>();
</script>

<template>
  <p v-if="error" class="section-state" role="alert">
    {{ error }}
    <ElButton link type="primary" @click="emit('retry')">重试</ElButton>
  </p>
  <p v-else-if="loading" class="section-state" role="status">{{ text || '正在加载…' }}</p>
  <p v-else class="section-state empty">{{ text }}</p>
</template>

<style scoped>
.section-state {
  padding: 16px;
  color: var(--erp-color-text-secondary);
  text-align: center;
}
</style>
