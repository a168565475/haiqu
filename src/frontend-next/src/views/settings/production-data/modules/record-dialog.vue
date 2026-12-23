<script setup lang="ts">
import { computed } from 'vue';
import { Upload } from '@element-plus/icons-vue';
import { useProtectedResourceUrls } from '@/composables/useProtectedResourceUrl';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { RecordEditor } from '../use-record-editor';

const { editor } = defineProps<{ editor: RecordEditor; categoryKey: string }>();
const { dialogVisible, dialogTitle, saving, saveError, form, sortOrder, fields, choices } = editor;
const { rawMaterialsEmptyText, fileInputKey, imagePreviewUrl, chooseImage, markImageForClear, saveRecord } = editor;

const imageResources = useProtectedResourceUrls(() => [imagePreviewUrl.value]);
const hints = computed(() => fields.value.map(field => field.hint).filter(Boolean));

function beforeClose(done: () => void) {
  if (!saving.value) done();
}
</script>

<template>
  <AppWindowDialog
    v-model="dialogVisible"
    :title="dialogTitle"
    :width="680"
    destroy-on-close
    :close-on-click-modal="!saving"
    :before-close="beforeClose"
  >
    <ElForm class="grid grid-cols-3 gap-x-16px" label-position="top" @submit.prevent>
      <ElFormItem v-for="field in fields" :key="field.key" :label="field.label" :required="field.required">
        <ElSelect
          v-if="field.choices"
          v-model="form[field.key]"
          filterable
          :clearable="!field.required"
          :placeholder="field.placeholder || '请选择'"
          :no-data-text="field.choices === 'rawMaterials' ? rawMaterialsEmptyText : undefined"
        >
          <ElOption v-for="item in choices[field.choices]" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
        <ElInput
          v-else
          v-model="form[field.key]"
          :maxlength="field.maxlength"
          :placeholder="field.placeholder"
          :aria-label="field.label"
        />
      </ElFormItem>
      <ElFormItem label="排序">
        <ElInputNumber
          v-model="sortOrder"
          class="w-112px!"
          :min="0"
          :max="999999"
          :value-on-clear="0"
          controls-position="right"
        />
      </ElFormItem>
      <ElFormItem v-if="categoryKey === 'color'" class="col-span-3" label="颜色图片">
        <div class="flex-y-center gap-16px">
          <ElImage
            v-if="imagePreviewUrl && imageResources.active.value"
            class="h-96px w-96px border-1 border-line rounded-4px border-solid"
            :src="imageResources.urlFor(imagePreviewUrl)"
            fit="contain"
          />
          <div v-else class="h-96px w-96px flex-center border-1 border-line rounded-4px border-dashed text-secondary">
            暂无图片
          </div>
          <div class="flex-col items-start gap-8px">
            <div class="flex-y-center gap-8px">
              <label class="image-button">
                <ElIcon><Upload /></ElIcon>
                选择图片
                <input
                  :key="fileInputKey"
                  type="file"
                  aria-label="颜色图片"
                  accept="image/jpeg,image/png,image/gif,image/webp"
                  @change="chooseImage"
                />
              </label>
              <ElButton v-if="imagePreviewUrl" @click="markImageForClear">清除图片</ElButton>
            </div>
            <span class="text-12px text-secondary leading-20px">支持 JPG、PNG、GIF、WebP，最大 5MB。</span>
          </div>
        </div>
      </ElFormItem>
      <ElFormItem class="col-span-3" label="说明">
        <ElInput v-model="form.description" maxlength="500" aria-label="说明" />
      </ElFormItem>
    </ElForm>
    <p v-for="hint in hints" :key="hint" class="text-12px text-secondary leading-20px">{{ hint }}</p>
    <ElAlert v-if="saveError" class="mt-12px" :title="saveError" type="error" :closable="false" show-icon />
    <template #footer>
      <ElButton :disabled="saving" @click="dialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="saveRecord">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.image-button {
  position: relative;
  display: inline-flex;
  height: 32px;
  align-items: center;
  gap: 6px;
  padding: 0 12px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  overflow: hidden;
  cursor: pointer;

  &:hover,
  &:focus-within {
    border-color: var(--erp-color-brand);
    color: var(--erp-color-selected-text);
  }

  input {
    position: absolute;
    inset: 0;
    opacity: 0;
    cursor: pointer;
  }
}
</style>
