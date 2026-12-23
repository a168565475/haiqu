<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';

/** 水单大图窗口 */
defineProps<{ image: { url: string; name: string } }>();
const emit = defineEmits<{ close: [] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="Boolean(image.url)"
    :title="image.name || '查看水单'"
    :width="900"
    :min-width="280"
    :minimizable="false"
    @update:model-value="emit('close')"
  >
    <img v-if="image.url" :src="image.url" :alt="image.name" class="slip-image" />
    <template #footer><ElButton @click="emit('close')">关闭</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped>
.slip-image {
  display: block;
  max-width: 100%;
  max-height: calc(100vh - 220px);
  margin: 0 auto;
  object-fit: contain;
}
</style>
