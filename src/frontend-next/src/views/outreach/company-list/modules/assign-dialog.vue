<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { OutreachChoice } from '@/types/outreach';

defineProps<{ owners: OutreachChoice[]; count: number; busy: boolean; error: string }>();
const visible = defineModel<boolean>({ required: true });
const ownerId = defineModel<string>('ownerId', { required: true });
const emit = defineEmits<{ submit: [] }>();
</script>

<template>
  <AppWindowDialog v-model="visible" title="改负责人" :width="420" :minimizable="false">
    <ElAlert v-if="error" class="mb-12px!" type="error" show-icon :closable="false" :title="error" />
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem :label="`把选中的 ${count} 家公司交给`">
        <ElSelect v-model="ownerId" class="w-240px!" clearable filterable placeholder="没有负责人">
          <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="busy" @click="emit('submit')">保存（{{ count }} 家）</ElButton>
    </template>
  </AppWindowDialog>
</template>
