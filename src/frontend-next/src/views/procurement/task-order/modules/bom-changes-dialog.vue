<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BomChangeRecords from '@/components/boms/bom-change-records.vue';
import type { BomChangeRecord } from '@/types/bomChange';

/** BOM 修改记录：改了什么、为什么改、已经下单的差多少 */
defineProps<{ records: BomChangeRecord[]; showProduct: boolean; canHide: boolean }>();
const emit = defineEmits<{ close: []; hide: [] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    title="BOM 修改记录"
    :width="1080"
    :min-width="280"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <BomChangeRecords :records="records" :show-product="showProduct" />
    <template #footer>
      <div class="w-full flex justify-end gap-8px">
        <ElButton @click="emit('close')">关闭</ElButton>
        <ElButton v-if="canHide" class="ml-0!" type="primary" @click="emit('hide')">知道了</ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
