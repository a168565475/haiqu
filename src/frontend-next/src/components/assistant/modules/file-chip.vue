<script setup lang="ts">
import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { Document, Download } from '@element-plus/icons-vue';
import { downloadFile } from '@/api/assistant';
import { downloadErrorMessage } from '@/utils/api-error';
import type { AssistantFile } from '@/types/assistant';
import { fileSize } from '../file-rules';

const props = defineProps<{ file: AssistantFile }>();
const loading = ref(false);

async function download() {
  loading.value = true;
  try {
    await downloadFile(props.file);
  } catch (error) {
    ElMessage.error(await downloadErrorMessage(error, { fallback: '没有下载成功，可能已经过期或删除。' }));
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <ElButton
    class="max-w-full"
    :icon="file.kind === 'EXPORT' ? Download : Document"
    :loading="loading"
    :title="`下载 ${file.name}`"
    @click="download"
  >
    <span class="ellipsis-text">{{ file.name }}</span>
    <span class="ml-6px flex-none text-secondary">{{ fileSize(file.size_bytes) }}</span>
  </ElButton>
</template>
