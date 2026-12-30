<script setup lang="ts">
import { ref, useTemplateRef } from 'vue';
import { ElMessage } from 'element-plus';
import { Close, Plus } from '@element-plus/icons-vue';
import { uploadBizFile } from '@/api/businessPurchasing';
import { useImagePaste } from '@/composables/useImagePaste';
import type { BizFile } from '@/types/businessPurchasing';
import ProtectedAttachmentLink from '@/components/common/ProtectedAttachmentLink.vue';
import ProtectedImage from '@/components/common/ProtectedImage.vue';
import { bizError } from './biz-access';
import { uploading as uploadingCount } from './uploads';

/** 一排小图：点加号选、Ctrl+V 粘贴、点叉去掉 */
const props = withDefaults(
  defineProps<{
    label: string;
    limit?: number;
    kind?: 'image' | 'document';
    readonly?: boolean;
    pasting?: boolean;
    large?: boolean;
    tiny?: boolean;
    /** 给了就是挑一张来看，不是点开附件 */
    current?: string;
  }>(),
  { limit: 10, kind: 'image', readonly: false, pasting: false, large: false, tiny: false, current: undefined }
);
const emit = defineEmits<{ added: [file: BizFile]; 'update:current': [id: string] }>();
const files = defineModel<BizFile[]>({ required: true });
const input = useTemplateRef<HTMLInputElement>('input');
const uploading = ref(false);

async function add(chosen: File[]) {
  if (props.readonly || uploading.value) return;
  uploading.value = true;
  uploadingCount.value += 1;
  try {
    for (const file of chosen.slice(0, props.limit - files.value.length)) {
      // 一张一张传，顺序和选的一样
      // eslint-disable-next-line no-await-in-loop
      const saved = await uploadBizFile(file, props.kind);
      files.value = [...files.value, saved];
      emit('added', saved);
    }
  } catch (error) {
    ElMessage.error(bizError(error, '上传失败，请重试。'));
  } finally {
    uploading.value = false;
    uploadingCount.value -= 1;
  }
}

function choose(event: Event) {
  const target = event.target as HTMLInputElement;
  add(Array.from(target.files ?? []));
  target.value = '';
}

const remove = (id: string) => {
  files.value = files.value.filter(file => file.id !== id);
};
defineExpose({ choose: () => input.value?.click() });
const isImage = (file: BizFile) => file.content_type.startsWith('image/');

useImagePaste(() => props.pasting && !props.readonly && files.value.length < props.limit, add);
</script>

<template>
  <div
    class="picker flex flex-wrap items-center gap-8px"
    :class="{ 'is-large': large, 'is-tiny': tiny }"
    role="group"
    :aria-label="label"
  >
    <div v-for="(file, index) in files" :key="file.id" class="thumb" :class="{ 'is-file': !isImage(file) }">
      <button
        v-if="current !== undefined"
        type="button"
        class="pick"
        :aria-pressed="current === file.id"
        :aria-label="`看第 ${index + 1} 张`"
        @click="emit('update:current', file.id)"
      >
        <ProtectedImage :src="file.url" :alt="file.name" />
      </button>
      <ProtectedAttachmentLink v-else :src="file.url" :filename="file.name" :title="file.name">
        <ProtectedImage v-if="isImage(file)" :src="file.url" :alt="file.name" />
        <template v-else>{{ file.name }}</template>
      </ProtectedAttachmentLink>
      <button v-if="!readonly" type="button" class="remove" :aria-label="`去掉 ${file.name}`" @click="remove(file.id)">
        <ElIcon :size="10"><Close /></ElIcon>
      </button>
    </div>
    <button
      v-if="!readonly && files.length < limit"
      type="button"
      class="add"
      :disabled="uploading"
      :aria-label="`添加${label}`"
      @click="input?.click()"
    >
      <ElIcon :class="{ 'is-loading': uploading }"><Plus /></ElIcon>
    </button>
    <input
      ref="input"
      hidden
      type="file"
      :multiple="limit > 1"
      :accept="kind === 'image' ? 'image/png,image/jpeg,image/gif,image/webp' : 'application/pdf,image/png,image/jpeg'"
      @change="choose"
    />
  </div>
</template>

<style scoped lang="scss">
.picker {
  --size: 48px;

  &.is-large {
    --size: 94px;
  }

  &.is-tiny {
    --size: 26px;
  }
}

.thumb,
.add {
  position: relative;
  width: var(--size);
  height: var(--size);
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-tag);
  background: var(--erp-color-surface);
}

.thumb :deep(img) {
  width: calc(var(--size) - 2px);
  height: calc(var(--size) - 2px);
  object-fit: contain;
}

.pick {
  display: block;
  padding: 0;
  background: transparent;
  cursor: pointer;

  &[aria-pressed='true'] {
    outline: 2px solid var(--erp-color-brand);
  }
}

.thumb.is-file {
  display: flex;
  align-items: center;
  width: auto;
  max-width: 220px;
  height: 32px;
  padding: 0 20px 0 8px;
}

.add {
  display: grid;
  place-items: center;
  border-style: dashed;
  color: var(--erp-color-text-secondary);
  cursor: pointer;
}

.remove {
  position: absolute;
  top: -6px;
  right: -6px;
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  color: var(--erp-color-surface);
  background: var(--erp-color-text-secondary);
  cursor: pointer;
}
</style>
