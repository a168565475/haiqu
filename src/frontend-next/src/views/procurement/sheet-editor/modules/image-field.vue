<script setup lang="ts">
import type { UploadFile } from 'element-plus';

/** 一张图片：看缩略图、点开大图、上传替换、移除 */
defineProps<{
  label: string;
  /** 按钮里的叫法，如“上传盖章” */
  noun: string;
  uploaded: boolean;
  src: string;
  editable: boolean;
  disabled: boolean;
}>();
const emit = defineEmits<{ upload: [file: File]; remove: [] }>();

function choose(file: UploadFile) {
  if (file.raw) emit('upload', file.raw);
}
</script>

<template>
  <div class="flex gap-12px">
    <span class="w-72px shrink-0 text-secondary">{{ label }}</span>
    <div class="min-w-0 flex-1">
      <ElImage
        v-if="uploaded && src"
        class="h-56px w-96px"
        :src="src"
        :preview-src-list="[src]"
        preview-teleported
        fit="contain"
        :alt="label"
      />
      <span v-else>{{ uploaded ? '已上传' : '未上传' }}</span>
      <div v-if="editable" class="flex flex-wrap items-center gap-8px">
        <ElUpload
          :auto-upload="false"
          :show-file-list="false"
          accept="image/png,image/jpeg,image/gif,image/webp"
          :disabled="disabled"
          @change="choose"
        >
          <ElButton link type="primary" :disabled="disabled">{{ uploaded ? '替换' : '上传' }}{{ noun }}</ElButton>
        </ElUpload>
        <ElButton v-if="uploaded" link type="danger" :disabled="disabled" @click="emit('remove')">
          移除{{ noun }}
        </ElButton>
      </div>
    </div>
  </div>
</template>
