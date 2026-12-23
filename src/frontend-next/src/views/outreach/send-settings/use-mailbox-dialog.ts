import { computed, reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { outreachErrorMessage, testMailboxReceive, testMailboxSend } from '@/api/outreach';
import type { MailSecurity, MailboxSendTest, SendingMailbox, SendingMailboxInput } from '@/types/outreach';
import { emptyMailboxForm, imapPortFor, mailboxForm } from './mailbox-form';
import type { SendSettings } from './use-send-settings';

/** 一个邮箱的发信、收信设置，以及测试发信、测试收信 */
export function useMailboxDialog({ page, load, saveMailbox }: Pick<SendSettings, 'page' | 'load' | 'saveMailbox'>) {
  const imapVisible = ref(false);
  const imapMailboxId = ref('');
  const imapForm = reactive(emptyMailboxForm());
  const newPassword = ref('');
  const saveError = ref('');
  const testing = ref(false);
  const sendingTest = ref(false);
  const testTo = ref('');
  const testResult = ref<MailboxSendTest | null>(null);

  const imapMailbox = computed(() => page.value?.mailboxes.find(item => item.id === imapMailboxId.value) || null);
  const imapDirty = computed(() => {
    const box = imapMailbox.value;
    if (!box) return false;
    const fields = Object.keys(imapForm) as Array<keyof typeof imapForm>;
    return Boolean(newPassword.value) || fields.some(key => imapForm[key] !== box[key]);
  });

  function openImap(mailbox: SendingMailbox) {
    imapMailboxId.value = mailbox.id;
    Object.assign(imapForm, mailboxForm(mailbox));
    saveError.value = '';
    testResult.value = null;
    testTo.value = mailbox.email_address;
    imapVisible.value = true;
  }

  // 关掉窗口后页面里不留填过的密码
  watch(imapVisible, () => {
    newPassword.value = '';
  });

  function securityChanged(value: MailSecurity) {
    imapForm.imap_port = imapPortFor(value, imapForm.imap_port);
  }

  async function saveImap() {
    const box = imapMailbox.value;
    if (!box) return;
    if (imapForm.imap_enabled && !imapForm.imap_host.trim()) {
      ElMessage.warning('打开收信前请先填收信服务器地址');
      return;
    }
    if (!imapForm.smtp_host.trim()) {
      ElMessage.warning('请填发信服务器地址');
      return;
    }
    const payload: SendingMailboxInput = {
      ...imapForm,
      imap_host: imapForm.imap_host.trim(),
      smtp_host: imapForm.smtp_host.trim()
    };
    if (newPassword.value) payload.password = newPassword.value;
    saveError.value = await saveMailbox(box, payload);
    if (saveError.value) return;
    newPassword.value = '';
    testResult.value = null;
    imapForm.signature = imapMailbox.value?.signature ?? imapForm.signature;
  }

  function showResult(result: MailboxSendTest) {
    testResult.value = result;
    ElMessage({ message: result.message, type: result.ok ? 'success' : 'error', duration: 6000 });
  }

  async function testSend() {
    const box = imapMailbox.value;
    if (!box) return;
    if (imapDirty.value) {
      ElMessage.warning('请先保存设置，再测试发信');
      return;
    }
    const to = testTo.value.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to)) {
      ElMessage.warning('请填收件地址');
      return;
    }
    sendingTest.value = true;
    testResult.value = null;
    try {
      showResult(await testMailboxSend(box.id, to));
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      sendingTest.value = false;
    }
  }

  async function testReceive() {
    const box = imapMailbox.value;
    if (!box) return;
    if (imapDirty.value) {
      ElMessage.warning('请先保存设置，再测试收信');
      return;
    }
    testing.value = true;
    testResult.value = null;
    try {
      showResult(await testMailboxReceive(box.id));
      await load();
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      testing.value = false;
    }
  }

  return {
    imapVisible,
    imapMailboxId,
    imapForm,
    newPassword,
    saveError,
    testing,
    sendingTest,
    testTo,
    testResult,
    imapMailbox,
    imapDirty,
    openImap,
    securityChanged,
    saveImap,
    testSend,
    testReceive
  };
}

export type MailboxDialog = ReturnType<typeof useMailboxDialog>;
