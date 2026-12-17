<script setup lang="ts">
defineProps<{ name?: string; pending?: boolean }>()
</script>

<template>
  <span v-if="pending" class="pending-name">
    <span v-if="name" class="name-text" :title="name">{{ name }}</span>
    <ElTag class="pending-catalog-tag" type="warning" size="small">待核</ElTag>
  </span>
  <template v-else>{{ name }}</template>
</template>

<style scoped>
.pending-name { display: inline-flex; align-items: center; gap: 5px; min-width: 0; max-width: 100%; vertical-align: middle; }
.name-text { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.pending-catalog-tag { flex-shrink: 0; }
</style>
