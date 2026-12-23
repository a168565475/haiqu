<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { recipientRules } from '../use-account-test';
import type { AccountTest } from '../use-account-test';

const { test } = defineProps<{ test: AccountTest }>();
const { testingVisible, sending, testError, testFormRef, testForm, selectedForTest, sendTest } = test;

function bindForm(instance: unknown) {
  testFormRef.value = instance as FormInstance | undefined;
}
</script>

<template>
  <AppWindowDialog v-model="testingVisible" title="测试发送" :width="460" destroy-on-close>
    <ElAlert v-if="testError" class="mb-12px" :title="testError" type="error" :closable="false" show-icon />
    <p class="mb-12px">将使用“{{ selectedForTest?.display_name }}”向指定地址发送一封固定测试邮件。</p>
    <ElForm :ref="bindForm" :model="testForm" :rules="recipientRules" label-position="top" @submit.prevent="sendTest">
      <ElFormItem label="测试收件邮箱" prop="recipient">
        <ElInput v-model="testForm.recipient" placeholder="test@example.com" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="testingVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="sending" @click="sendTest">发送测试邮件</ElButton>
    </template>
  </AppWindowDialog>
</template>
