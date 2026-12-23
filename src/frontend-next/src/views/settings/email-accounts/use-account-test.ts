import { reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { FormInstance, FormRules } from 'element-plus';
import { fetchEmailAccount, sendEmailAccountTest } from '@/api/emailAccounts';
import { apiErrorMessage } from '@/utils/api-error';
import type { EmailAccount } from '@/types/emailAccount';

export const recipientRules: FormRules = {
  recipient: [{ required: true, type: 'email', message: '请填写有效测试收件邮箱', trigger: 'blur' }]
};

export function useAccountTest(reload: () => Promise<void>) {
  const testingVisible = ref(false);
  const sending = ref(false);
  const testError = ref('');
  const testFormRef = ref<FormInstance>();
  const testForm = reactive({ recipient: '' });
  const selectedForTest = ref<EmailAccount | null>(null);

  function openTest(account: EmailAccount) {
    selectedForTest.value = account;
    testForm.recipient = '';
    testError.value = '';
    testingVisible.value = true;
    testFormRef.value?.clearValidate();
  }

  async function sendTest() {
    const valid = await testFormRef.value?.validate().catch(() => false);
    if (!valid || !selectedForTest.value) return;
    sending.value = true;
    testError.value = '';
    try {
      const current = await fetchEmailAccount(selectedForTest.value.id);
      await sendEmailAccountTest(current.data.id, testForm.recipient, current.etag);
      ElMessage.success('测试邮件已被 SMTP 服务接受，请前往收件箱确认。');
      testingVisible.value = false;
    } catch (error) {
      testError.value = apiErrorMessage(error, { fallback: '测试邮件发送失败，请检查 SMTP 参数与授权码。' });
    }
    // 成功或失败都会改变账户的最近测试结果
    await reload();
    sending.value = false;
  }

  return { testingVisible, sending, testError, testFormRef, testForm, selectedForTest, openTest, sendTest };
}

export type AccountTest = ReturnType<typeof useAccountTest>;
