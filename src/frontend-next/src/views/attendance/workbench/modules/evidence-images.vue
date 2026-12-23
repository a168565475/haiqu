<script setup lang="ts">
import { useTemplateRef } from 'vue';
import type { WorkbenchDayAttachment } from '@/types/attendance';

/** 凭证缩略图，点开放大；可编辑时能上传和删除 */
defineProps<{
  items: WorkbenchDayAttachment[];
  limit: number;
  editable?: boolean;
  uploading?: boolean;
  deletingId?: string;
}>();
const emit = defineEmits<{ upload: [files: File[]]; remove: [item: WorkbenchDayAttachment] }>();
const picker = useTemplateRef<HTMLInputElement>('picker');

function pickFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = '';
  emit('upload', files);
}
</script>

<template>
  <div>
    <div v-if="editable" class="flex flex-wrap items-center gap-8px">
      <input
        ref="picker"
        class="hidden"
        type="file"
        accept="image/jpeg,image/png,image/gif,image/webp"
        multiple
        aria-label="凭证图片"
        @change="pickFiles"
      />
      <ElButton :loading="uploading" :disabled="items.length >= limit" @click="picker?.click()">
        上传图片（{{ items.length }}/{{ limit }}）
      </ElButton>
      <span class="text-12px text-secondary">JPG/PNG/WebP，单张 ≤ 5MB，选好就保存，点图可放大</span>
    </div>
    <div v-if="items.length" class="mt-8px flex flex-wrap gap-8px">
      <div v-for="(item, index) in items" :key="item.id" class="w-72px">
        <ElImage
          class="block h-72px w-72px border-1 border-line rounded-6px border-solid"
          :src="item.preview_url"
          :preview-src-list="items.map(attachment => attachment.preview_url)"
          :initial-index="index"
          preview-teleported
          fit="cover"
        />
        <ElButton
          v-if="editable"
          class="w-full"
          link
          type="danger"
          size="small"
          :disabled="deletingId === item.id"
          @click="emit('remove', item)"
        >
          删除
        </ElButton>
      </div>
    </div>
  </div>
</template>
