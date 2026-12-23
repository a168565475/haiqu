<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BilingualSelect from '../../BilingualSelect.vue';
import type { useGuidedPresets } from '../use-guided-presets';
import { useSearchPageContext } from '../use-search-page';
import GuidedChoices from './guided-choices.vue';

const props = defineProps<{ presets: ReturnType<typeof useGuidedPresets> }>();
const { page, busy, productCatalog, buyerCatalog } = useSearchPageContext();
const { presetsOpen, presetsError, drafts, activeId, active, canAdd, canRemove, addPreset, removePreset, savePresets } =
  props.presets;
</script>

<template>
  <AppWindowDialog v-model="presetsOpen" title="现成指令" :width="760" :close-on-click-modal="false">
    <ElAlert v-if="presetsError" class="mb-12px!" type="error" show-icon :closable="false" :title="presetsError" />
    <div class="mb-16px flex flex-wrap gap-8px">
      <ElRadioGroup v-model="activeId" aria-label="选择要改的指令">
        <ElRadioButton v-for="item in drafts" :key="item.id" :value="item.id">
          {{ item.name || '新指令' }}
        </ElRadioButton>
      </ElRadioGroup>
      <ElButton :icon="Plus" :disabled="!canAdd" @click="addPreset">新增</ElButton>
    </div>
    <ElForm v-if="active" :key="active.id" label-position="top" @submit.prevent>
      <div class="grid grid-cols-2 gap-x-16px">
        <ElFormItem label="名称" required><ElInput v-model="active.name" maxlength="20" /></ElFormItem>
        <ElFormItem label="规模">
          <ElSelect v-model="active.size">
            <ElOption v-for="item in page?.guided.sizes" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="买家类型">
          <BilingualSelect v-model="active.buyer_types" :options="buyerCatalog" allow-create placeholder="不限" />
        </ElFormItem>
        <ElFormItem label="主推品类" required>
          <BilingualSelect v-model="active.products" :options="productCatalog" allow-create placeholder="选择或输入" />
        </ElFormItem>
        <ElFormItem label="客户痛点">
          <GuidedChoices v-model="active.pains" :options="page?.guided.pains ?? []" :max-tags="1" placeholder="不限" />
        </ElFormItem>
        <ElFormItem label="搜索方向" required>
          <GuidedChoices
            v-model="active.directions"
            :options="page?.guided.directions ?? []"
            placeholder="选择搜索方向"
          />
        </ElFormItem>
      </div>
    </ElForm>
    <template #footer>
      <div class="flex justify-end gap-8px">
        <ElButton class="mr-auto" type="danger" plain :disabled="!canRemove" @click="removePreset">删除这套</ElButton>
        <ElButton @click="presetsOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy === 'presets'" @click="savePresets">保存</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
