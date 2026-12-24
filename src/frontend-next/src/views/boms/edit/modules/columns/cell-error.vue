<script setup lang="ts">
/** 格子下面的一行红字，说明这一格哪里不对 */
defineProps<{ text?: string }>();
</script>

<template>
  <p v-if="text" class="cell-error" role="alert">{{ text }}</p>
</template>

<style scoped lang="scss">
.cell-error {
  margin-top: 2px;
  color: var(--erp-color-danger);
  font-size: 12px;
  line-height: 16px;
}
</style>
