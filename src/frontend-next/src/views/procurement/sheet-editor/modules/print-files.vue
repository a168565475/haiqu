<script setup lang="ts">
import { computed } from 'vue';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import PackagingPrintFiles from '../../PackagingPrintFiles.vue';

/** 包材的唛头和印刷附件，按明细分开 */
const props = defineProps<{ sheet: SupplierPurchaseSheet }>();

const groups = computed(() =>
  props.sheet.content_snapshot.lines
    .map(line => ({
      id: line.source_purchase_order_line_id,
      name: line.part_name,
      files: (props.sheet.print_files ?? []).filter(
        file => file.purchase_line_id === line.source_purchase_order_line_id
      )
    }))
    .filter(group => group.files.length)
);
</script>

<template>
  <ul class="flex-col gap-8px">
    <li v-for="group in groups" :key="group.id">
      <span class="mr-8px">{{ group.name }}</span>
      <PackagingPrintFiles :files="group.files" />
    </li>
  </ul>
</template>
