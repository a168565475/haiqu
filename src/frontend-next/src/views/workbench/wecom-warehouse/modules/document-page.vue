<script setup lang="ts">
import type { WarehouseDrill } from '@/types/warehouseWorkbench';
import DocumentView from '../../warehouse/modules/document-view.vue';
import { useDocuments } from '../../warehouse/use-documents';

const props = defineProps<{ initial: WarehouseDrill }>();
const documents = useDocuments(props.initial);
const { title } = documents;
</script>

<template>
  <main class="mx-auto box-border max-w-760px w-full break-words px-12px pb-24px">
    <RouterLink
      class="min-h-44px inline-flex items-center text-primary"
      :to="{ name: 'warehouse-webview', params: { queue: '' } }"
    >
      ‹ 仓库待办
    </RouterLink>
    <h1 class="webview-title mb-12px text-18px font-600">{{ title }}</h1>
    <DocumentView :documents="documents" mobile />
  </main>
</template>
