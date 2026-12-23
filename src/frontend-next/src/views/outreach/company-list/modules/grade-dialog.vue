<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { OutreachChoice } from '@/types/outreach';
import { useLeadDetailContext } from '../use-lead-detail';

defineProps<{ grades: OutreachChoice[] }>();
const { detail, gradeForm, verifyBusy, saveGrade } = useLeadDetailContext();
</script>

<template>
  <AppWindowDialog v-model="gradeForm.visible" title="人工定级" :width="460" :minimizable="false">
    <ElAlert
      v-if="gradeForm.error"
      class="mb-12px!"
      type="error"
      show-icon
      :closable="false"
      :title="gradeForm.error"
    />
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem label="等级" required>
        <ElSelect v-model="gradeForm.grade" class="w-200px!" placeholder="选择等级">
          <ElOption v-for="item in grades" :key="item.value" :label="item.label" :value="item.value" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="理由" required>
        <ElInput v-model="gradeForm.reason" type="textarea" :rows="3" maxlength="1000" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton v-if="detail?.grade_source === 'MANUAL'" :loading="verifyBusy" @click="saveGrade(true)">
        交回系统
      </ElButton>
      <ElButton @click="gradeForm.visible = false">取消</ElButton>
      <ElButton type="primary" :loading="verifyBusy" @click="saveGrade()">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>
