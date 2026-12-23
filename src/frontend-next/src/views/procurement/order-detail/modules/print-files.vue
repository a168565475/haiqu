<script setup lang="ts">
import { computed } from 'vue';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';
import PackagingPrintFiles from '../../PackagingPrintFiles.vue';

/** 包材每一项的唛头和印刷附件 */
const props = defineProps<{ order: PurchaseOrderReadDetail }>();

const items = computed(() =>
  props.order.lines
    .map(line => ({
      line,
      files: (props.order.print_files ?? []).filter(file => file.purchase_line_id === line.id)
    }))
    .filter(item => item.files.length)
);
</script>

<template>
  <div v-if="items.length" class="flex-col gap-8px p-16px">
    <div v-for="{ line, files } in items" :key="line.id">
      第 {{ line.line_number }} 项 · {{ line.part_name }} · 唛头 / 印刷附件
      <PackagingPrintFiles :files="files" />
    </div>
  </div>
</template>
