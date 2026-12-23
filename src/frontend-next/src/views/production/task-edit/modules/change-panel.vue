<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import type { FieldChange } from '../use-task-edit';

/** 一直停在右侧，改到哪里都能看到本次改了什么、保存后会怎样 */
const syncMode = defineModel<'SYNC' | 'KEEP'>({ required: true });
defineProps<{ changes: FieldChange[]; statusEffect: string; showBomSync: boolean }>();
</script>

<template>
  <PagePanel title="本次修改" :note="changes.length ? `${changes.length} 项` : ''">
    <p v-if="!changes.length" class="text-secondary">还没有修改</p>
    <ul v-else class="flex-col gap-10px">
      <li v-for="item in changes" :key="item.key" class="break-words" data-change>
        <strong class="block font-500">{{ item.label }}</strong>
        <span class="text-secondary line-through">{{ item.before }}</span>
        <span class="ml-8px text-primary">{{ item.after }}</span>
      </li>
    </ul>
    <template v-if="changes.length">
      <p class="mt-12px border-t-1 border-line border-solid pt-12px" data-status-effect>{{ statusEffect }}</p>
      <div v-if="showBomSync" class="mt-12px">
        <span class="mb-4px block text-secondary">关联 BOM</span>
        <ElRadioGroup v-model="syncMode" class="sync-options">
          <ElRadio value="SYNC">同步修改，已确认的 BOM 生成新版本并需重新确认</ElRadio>
          <ElRadio value="KEEP">只保存任务，保留当前 BOM</ElRadio>
        </ElRadioGroup>
      </div>
    </template>
  </PagePanel>
</template>

<style scoped lang="scss">
.sync-options {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;

  :deep(.el-radio) {
    height: auto;
    align-items: flex-start;
    margin-right: 0;
    white-space: normal;
  }

  :deep(.el-radio__label) {
    line-height: 18px;
  }
}
</style>
