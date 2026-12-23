<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { PublicOptions } from '../use-public-options';

const { options } = defineProps<{ options: PublicOptions }>();
const { dialogVisible, editing, saving, saveError, isDimension, field, form, tubeOptions, save } = options;

const title = computed(
  () => `${editing.value ? '编辑' : '新增'}${isDimension.value ? '形状规格' : field.value?.label || '属性'}`
);

function beforeClose(done: () => void) {
  if (!saving.value) done();
}
</script>

<template>
  <AppWindowDialog
    v-model="dialogVisible"
    :title="title"
    :width="600"
    destroy-on-close
    :close-on-click-modal="!saving"
    :close-on-press-escape="!saving"
    :before-close="beforeClose"
  >
    <ElForm class="grid grid-cols-3 gap-x-16px" label-position="top" :disabled="saving" @submit.prevent>
      <template v-if="isDimension">
        <ElFormItem label="形状" required>
          <ElInput v-if="editing && 'shape_name' in editing" :model-value="editing.shape_name" disabled />
          <ElSelect v-else v-model="form.shape" filterable placeholder="选择已有形状">
            <ElOption v-for="item in tubeOptions.shapes" :key="item.id" :label="item.shape_name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="规格" required>
          <ElInput v-if="editing && 'diameter_value' in editing" :model-value="editing.diameter_value" disabled />
          <ElSelect v-else v-model="form.diameter" filterable placeholder="选择已有规格">
            <ElOption
              v-for="item in tubeOptions.diameters"
              :key="item.id"
              :label="item.diameter_value"
              :value="item.id"
            />
          </ElSelect>
        </ElFormItem>
      </template>
      <ElFormItem v-else class="col-span-2" :label="field?.label || '属性值'" required>
        <ElInput v-model="form.value" maxlength="300" :aria-label="field?.label || '属性值'" />
      </ElFormItem>
      <ElFormItem label="排序">
        <ElInputNumber v-model="form.sort_order" class="w-112px!" :min="0" :precision="0" controls-position="right" />
      </ElFormItem>
      <ElFormItem class="col-span-3" label="说明">
        <ElInput v-model="form.description" type="textarea" :rows="2" maxlength="500" aria-label="说明" />
      </ElFormItem>
    </ElForm>
    <p v-if="isDimension" class="text-12px text-secondary leading-20px">
      {{
        editing
          ? '形状和规格对应关系固定；需要调整时，请停用旧关系并新增。'
          : '缺少选项时，请先取消，在管材分组维护形状或规格，再新增关联。'
      }}
    </p>
    <ElAlert v-if="saveError" class="mt-12px" :title="saveError" type="error" :closable="false" show-icon />
    <template #footer>
      <ElButton :disabled="saving" @click="dialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
