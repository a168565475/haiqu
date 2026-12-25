<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { TaskOrderLine } from '@/types/taskOrder';
import { purchaseMaterialName, purchaseMaterialSpecification } from '../../purchaseMaterialDisplay';
import { demandText } from '../task-lines';

/** 已经买够的物料又要补买：选中后回到采购明细，数量自己填 */
defineProps<{ lines: TaskOrderLine[] }>();
const emit = defineEmits<{ close: []; confirm: [ids: string[]] }>();
const selected = ref<string[]>([]);
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    title="再买一些"
    :width="560"
    :min-width="280"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <ElCheckboxGroup v-model="selected" class="buy-more" aria-label="要补买的物料">
      <ElCheckbox v-for="line in lines" :key="line.id" :value="line.id">
        <strong class="font-600">{{ purchaseMaterialName(line.source_snapshot) }}</strong>
        <span class="ml-8px text-secondary">{{ purchaseMaterialSpecification(line.source_snapshot) }}</span>
        <span class="ml-8px text-12px text-secondary">需求 {{ demandText(line) }}</span>
      </ElCheckbox>
    </ElCheckboxGroup>
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton @click="emit('close')">取消</ElButton>
        <ElButton class="ml-0!" type="primary" :disabled="!selected.length" @click="emit('confirm', selected)">
          加到采购明细
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.buy-more {
  display: flex;
  flex-direction: column;
}

.buy-more .el-checkbox {
  height: auto;
  min-height: 36px;
  margin: 0;
  white-space: normal;
}
</style>
