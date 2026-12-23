import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { FormInstance, FormRules } from 'element-plus';
import { createEmailAccount, fetchEmailAccount, updateEmailAccount } from '@/api/emailAccounts';
import { apiErrorMessage } from '@/utils/api-error';
import type { EmailAccount, EmailAccountInput } from '@/types/emailAccount';
import { emailProviderGuides } from './provider-guides';
import type { EmailProviderKey } from './provider-guides';

const emptyForm = (): EmailAccountInput => ({
  display_name: '',
  sender_name: '',
  sender_email: '',
  smtp_host: '',
  smtp_port: 587,
  smtp_username: '',
  smtp_password: '',
  smtp_security: 'STARTTLS',
  is_enabled: true
});

export const accountRules: FormRules<EmailAccountInput> = {
  display_name: [{ required: true, message: '请填写配置名称', trigger: 'blur' }],
  sender_email: [{ required: true, type: 'email', message: '请填写有效发件邮箱', trigger: 'blur' }],
  smtp_host: [{ required: true, message: '请填写 SMTP 服务器', trigger: 'blur' }],
  smtp_port: [
    { required: true, type: 'number', min: 1, max: 65535, message: '端口范围为 1 至 65535', trigger: 'blur' }
  ],
  smtp_username: [{ required: true, message: '请填写 SMTP 用户名', trigger: 'blur' }],
  smtp_security: [{ required: true, message: '请选择加密方式', trigger: 'change' }]
};

/** 新增、编辑邮件账户。已保存的授权码不会读回来，编辑时留空表示不改 */
export function useAccountEditor(reload: () => Promise<void>) {
  const editorVisible = ref(false);
  const saving = ref(false);
  const saveError = ref('');
  const editingId = ref<string | null>(null);
  const formRef = ref<FormInstance>();
  const form = reactive(emptyForm());
  const selectedProviderKey = ref<EmailProviderKey>('qq');
  const editorTitle = computed(() => (editingId.value ? '编辑邮件账户' : '新增邮件账户'));
  const selectedProviderGuide = computed(
    () => emailProviderGuides.find(item => item.key === selectedProviderKey.value) || emailProviderGuides.at(-1)!
  );

  function applyProviderPreset(providerKey: EmailProviderKey) {
    selectedProviderKey.value = providerKey;
    const provider = emailProviderGuides.find(item => item.key === providerKey);
    if (!provider?.supported || !provider.smtpHost || !provider.smtpPort || !provider.smtpSecurity) return;
    form.smtp_host = provider.smtpHost;
    form.smtp_port = provider.smtpPort;
    form.smtp_security = provider.smtpSecurity;
  }

  function openCreate() {
    editingId.value = null;
    saveError.value = '';
    Object.assign(form, emptyForm());
    applyProviderPreset('qq');
    formRef.value?.clearValidate();
    editorVisible.value = true;
  }

  async function openEdit(account: EmailAccount) {
    saving.value = true;
    saveError.value = '';
    try {
      const { data } = await fetchEmailAccount(account.id);
      editingId.value = data.id;
      Object.assign(form, {
        display_name: data.display_name,
        sender_name: data.sender_name,
        sender_email: data.sender_email,
        smtp_host: data.smtp_host,
        smtp_port: data.smtp_port,
        smtp_username: data.smtp_username,
        smtp_password: '',
        smtp_security: data.smtp_security,
        is_enabled: data.is_enabled
      });
      selectedProviderKey.value = emailProviderGuides.find(item => item.smtpHost === data.smtp_host)?.key || 'other';
      editorVisible.value = true;
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, { fallback: '读取邮件账户失败，请重试。' }));
    } finally {
      saving.value = false;
    }
  }

  async function submit() {
    if (!editingId.value) {
      await createEmailAccount({ ...form });
      ElMessage.success('邮件账户已新增。');
      return;
    }
    const current = await fetchEmailAccount(editingId.value);
    const payload: Partial<EmailAccountInput> = { ...form };
    if (!payload.smtp_password) delete payload.smtp_password;
    await updateEmailAccount(editingId.value, payload, current.etag);
    ElMessage.success('邮件账户已更新。');
  }

  async function saveAccount() {
    if (!selectedProviderGuide.value.supported) {
      ElMessage.warning('当前系统尚不支持 Outlook / Microsoft 365 所需的 OAuth2 现代授权。');
      return;
    }
    const valid = await formRef.value?.validate().catch(() => false);
    if (!valid) return;
    if (!editingId.value && !form.smtp_password) {
      ElMessage.warning('新增邮件账户必须填写 SMTP 授权码。');
      return;
    }
    saving.value = true;
    saveError.value = '';
    try {
      await submit();
      editorVisible.value = false;
      form.smtp_password = '';
      await reload();
    } catch (error) {
      saveError.value = apiErrorMessage(error, { fallback: '邮件账户保存失败，请检查输入后重试。' });
    } finally {
      saving.value = false;
    }
  }

  return {
    editorVisible,
    saving,
    saveError,
    editingId,
    formRef,
    form,
    selectedProviderKey,
    editorTitle,
    selectedProviderGuide,
    applyProviderPreset,
    openCreate,
    openEdit,
    saveAccount
  };
}

export type AccountEditor = ReturnType<typeof useAccountEditor>;
