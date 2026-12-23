<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { useProtectedResourceActions } from '@/composables/useProtectedResourceUrl'
import type { PackagingPrintFile } from '@/types/purchaseOrder'

const props = defineProps<{ files?: PackagingPrintFile[]; selected?: File[]; editable?: boolean; receiving?: boolean }>()
const emit = defineEmits<{ change: [files: File[]] }>()
const resources = useProtectedResourceActions()
const localPreview = ref<File | null>(null)
const localUrl = ref('')
const visible = ref(false)
watch(localPreview, (file, _, cleanup) => {
  localUrl.value = file ? URL.createObjectURL(file) : ''
  if (localUrl.value) {
    const url = localUrl.value
    cleanup(() => URL.revokeObjectURL(url))
  }
})
function selectFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = [...(props.selected ?? []), ...Array.from(input.files ?? [])]
  input.value = ''
  if (files.some(file => file.size > 5 * 1024 * 1024 || !file.size)) {
    ElMessage.error('每份附件须大于 0 字节且不超过 5 MB。')
    return
  }
  if (files.some(file => !/\.(jpe?g|png|gif|webp|pdf)$/i.test(file.name))) {
    ElMessage.error('请选择 JPG、PNG、GIF、WebP 或 PDF 文件。')
    return
  }
  emit('change', files)
}
async function open(file: PackagingPrintFile) {
  const scope = props.receiving ? 'material-inventory' : 'packaging-purchase-groups'
  const url = '/api/v1/' + scope + '/print-files/' + file.id + '/'
  try {
    if (file.content_type === 'application/pdf') await resources.download(url, file.original_name)
    else {
      await resources.preview(url, file.original_name)
      visible.value = true
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '文件读取失败。')
  }
}
function close() {
  visible.value = false
  localPreview.value = null
  resources.closePreview()
}
</script>
<template>
  <span class="print-files">
    <label v-if="editable" class="select-files">选择附件<input type="file" multiple accept=".jpg,.jpeg,.png,.gif,.webp,.pdf" @change="selectFiles" /></label>
    <span v-for="(file, index) in selected" :key="index">
      <button v-if="/\.(jpe?g|png|gif|webp)$/i.test(file.name)" type="button" @click="localPreview = file; visible = true">{{ file.name }}</button>
      <span v-else>{{ file.name }}</span>
      <button v-if="editable" type="button" :aria-label="'移除 ' + file.name" @click="emit('change', selected!.filter((_, i) => i !== index))">×</button>
    </span>
    <button v-for="file in files" :key="file.id" type="button" @click="open(file)">{{ file.original_name }}</button>
    <AppWindowDialog v-if="visible" :model-value="visible" title="唛头 / 印刷图预览" :minimizable="false" @update:model-value="close">
      <img class="print-preview" :src="localUrl || resources.previewUrl.value" :alt="localPreview?.name || resources.previewName.value" />
    </AppWindowDialog>
  </span>
</template>
<style scoped>
.print-files { display: inline-flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; overflow-wrap: anywhere; }
.select-files, button { cursor: pointer; color: var(--el-color-primary); }
.select-files input { position: absolute; width: 1px; height: 1px; opacity: 0; }
.select-files:focus-within { outline: 2px solid currentColor; }
button { background: none; border: 0; font: inherit; padding: 0; }
.print-preview { max-width: 100%; max-height: 70vh; display: block; margin: auto; }
</style>
