<script setup lang="ts">
import { onUnmounted, ref } from 'vue';
import { desktop } from '@/utils/desktop';

const available = ref(false);
const unsubscribe = desktop()?.onNewVersion(() => {
  available.value = true;
});
onUnmounted(() => unsubscribe?.());

function refresh() {
  location.reload();
}
</script>

<template>
  <button v-if="available" type="button" class="refresh-button" @click="refresh">有新版，刷新</button>
</template>

<style scoped lang="scss">
.refresh-button {
  flex: none;
  height: 36px;
  padding: 0 10px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-brand);
  background: transparent;
  font-size: 14px;
  white-space: nowrap;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }
}
</style>
