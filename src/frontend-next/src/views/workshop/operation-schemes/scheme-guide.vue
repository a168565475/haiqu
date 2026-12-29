<script setup lang="ts">
import FormGuide from '@/components/guide/form-guide.vue';
import { schemePhases, schemeSteps, schemeTable } from './scheme-steps';
import type { SchemeEditor } from './use-scheme-editor';

/** “教我建方案”：在真实的编辑窗口里一步步带着填，点了才加载 */
defineProps<{ editor: SchemeEditor }>();
const emit = defineEmits<{ close: [] }>();
</script>

<template>
  <FormGuide
    :steps="guide => schemeSteps(editor, guide)"
    :phases="schemePhases(editor)"
    :paused="!editor.visible.value || editor.loading.value || editor.saving.value || editor.unreadable.value"
    :area="schemeTable"
    :finished="() => editor.saved.value"
    :notice="() => ({ title: '方案存好了', message: '去新建工价，选用这个方案，工序和工价会自动带出来。' })"
    @close="emit('close')"
  />
</template>
