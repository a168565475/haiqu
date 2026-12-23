<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { WarehouseDrill } from '@/types/warehouseWorkbench';
import { useDocuments } from '../use-documents';
import DocumentView from './document-view.vue';

const props = defineProps<{ initial: WarehouseDrill; today?: string }>();
const emit = defineEmits<{ close: [] }>();
const documents = useDocuments(props.initial);
const { title } = documents;
</script>

<template>
  <AppWindowDialog
    :model-value="true"
    :title="title"
    :width="1080"
    :min-width="300"
    :minimizable="false"
    @update:model-value="value => value || emit('close')"
  >
    <DocumentView :documents="documents" :today="today" />
  </AppWindowDialog>
</template>
