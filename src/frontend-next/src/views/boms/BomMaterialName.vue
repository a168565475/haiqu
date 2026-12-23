<script setup lang="ts">
defineProps<{ name?: string; pending?: boolean; aiCreated?: string[] }>()
</script>

<template>
  <span v-if="pending || aiCreated?.length" class="pending-name">
    <span v-if="name" class="name-text" :title="name">{{ name }}</span>
    <ElTag v-if="pending" class="pending-catalog-tag" type="warning" size="small">待核</ElTag>
    <ElTooltip v-if="aiCreated?.length" placement="top" :show-after="150">
      <template #content>
        <div v-for="(item, index) in aiCreated" :key="index" class="ai-created-detail">{{ item }}</div>
      </template>
      <ElTag class="ai-created-tag" size="small" tabindex="0" :aria-label="'AI 新建，' + aiCreated.join('，')">AI 新建</ElTag>
    </ElTooltip>
  </span>
  <template v-else>{{ name }}</template>
</template>

<style scoped>
.pending-name { display: inline-flex; align-items: center; gap: 4px; min-width: 0; max-width: 100%; vertical-align: middle; }
.name-text { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.pending-catalog-tag, .ai-created-tag { flex-shrink: 0; padding-inline: 4px; }
.ai-created-tag { cursor: help; pointer-events: auto; }
.ai-created-detail { max-width: min(420px, 70vw); white-space: normal; overflow-wrap: anywhere; }
</style>
