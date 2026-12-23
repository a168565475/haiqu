<script setup lang="ts">
import { computed } from 'vue';
import type { ImportBatchDetail, OutreachChoice } from '@/types/outreach';

/** 导入预览上半部分：归属和列对应 */
const props = defineProps<{ batch: ImportBatchDetail; owners: OutreachChoice[] }>();
const emit = defineEmits<{
  changeOwner: [value: string];
  changeSource: [value: string];
  changeMapping: [field: string, column: number | undefined];
}>();

const columnOptions = computed(() =>
  props.batch.headers.map((label, index) => ({ value: index, label: label || `第 ${index + 1} 列` }))
);
</script>

<template>
  <section class="flex-col gap-16px">
    <div class="flex flex-wrap items-center gap-x-24px gap-y-8px">
      <span>
        <span class="mr-8px text-secondary">文件</span>
        {{ batch.file_name }}（{{ batch.analysis.counts.rows ?? 0 }} 行）
      </span>
      <span>
        <span class="mr-8px text-secondary">状态</span>
        {{ batch.status_label }}
      </span>
      <label class="flex-y-center gap-8px">
        <span class="text-secondary">负责人</span>
        <ElSelect
          :model-value="batch.owner_id || ''"
          class="w-144px!"
          filterable
          placeholder="没有负责人"
          @change="emit('changeOwner', $event)"
        >
          <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </label>
      <label class="flex-y-center gap-8px">
        <span class="text-secondary">来源</span>
        <ElSelect
          :model-value="batch.source_channel_id || ''"
          class="w-144px!"
          clearable
          placeholder="未指定"
          @change="emit('changeSource', $event)"
        >
          <ElOption v-for="item in batch.source_options" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </label>
    </div>

    <div>
      <h3 class="mb-8px text-15px font-600">列对应</h3>
      <div class="grid grid-cols-5 gap-x-16px gap-y-10px">
        <label v-for="field in batch.fields_info" :key="field.value" class="min-w-0 flex-col gap-4px">
          <span class="text-secondary">
            {{ field.label }}
            <span v-if="field.required" class="text-danger">*</span>
          </span>
          <ElSelect
            :model-value="batch.mapping[field.value] ?? undefined"
            clearable
            placeholder="不导入"
            @change="emit('changeMapping', field.value, $event)"
          >
            <ElOption v-for="column in columnOptions" :key="column.value" :label="column.label" :value="column.value" />
          </ElSelect>
        </label>
      </div>
    </div>
  </section>
</template>
