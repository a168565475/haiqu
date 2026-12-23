import { computed, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchSendSettings, outreachErrorMessage, updateSendSettings, updateSendingMailbox } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { SendSettingsPage, SendingMailbox, SendingMailboxInput, Versioned } from '@/types/outreach';

/** 发信设置页的数据：每次保存后接口都返回整页，统一在 apply 里换上 */
export function useSendSettings() {
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('mailer.view_sendsettings'));
  const canEdit = computed(() => auth.hasPermission('mailer.change_sendsettings'));
  const canEditMailbox = computed(() => auth.hasPermission('mailer.change_mailbox'));
  const canAddMailbox = computed(() => auth.hasPermission('mailer.add_mailbox'));

  const loading = ref(false);
  const saving = ref(false);
  const errorMessage = ref('');
  const page = ref<SendSettingsPage | null>(null);
  const etag = ref<string | null>(null);
  const mailboxBusy = ref('');
  const form = reactive({
    daily_limit: 200,
    window_start_hour: 9,
    window_end_hour: 17,
    min_gap_seconds: 60,
    max_gap_seconds: 180,
    fallback_timezone: 'Europe/Berlin',
    mailbox_daily_cap: 50,
    imap_interval_minutes: 2,
    track_opens: false
  });
  const fields = Object.keys(form) as Array<keyof typeof form>;
  const dirty = computed(() => {
    const saved = page.value?.settings;
    return Boolean(saved) && fields.some(key => form[key] !== saved?.[key]);
  });
  useUnsavedChanges(() => canEdit.value && dirty.value);

  function apply(result: Versioned<SendSettingsPage>) {
    page.value = result.data;
    etag.value = result.etag;
    const { settings } = result.data;
    Object.assign(form, Object.fromEntries(fields.map(key => [key, settings[key]])));
  }

  async function load() {
    loading.value = true;
    errorMessage.value = '';
    try {
      apply(await fetchSendSettings());
    } catch (error) {
      // 刷新失败时保留页面和打开着的窗口，只提示原因
      if (page.value) ElMessage.error(outreachErrorMessage(error));
      else errorMessage.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function save() {
    if (!etag.value) return;
    if (form.window_start_hour >= form.window_end_hour) {
      ElMessage.warning('结束时间必须晚于开始时间');
      return;
    }
    if (form.min_gap_seconds > form.max_gap_seconds) {
      ElMessage.warning('最大间隔不能小于最小间隔');
      return;
    }
    saving.value = true;
    try {
      apply(await updateSendSettings({ ...form }, etag.value));
      ElMessage.success('已保存');
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      saving.value = false;
    }
  }

  /** 改一个邮箱，返回失败原因，成功返回空；失败后重新读取，下次提交用最新版本号 */
  async function saveMailbox(mailbox: SendingMailbox, payload: SendingMailboxInput) {
    mailboxBusy.value = mailbox.id;
    try {
      apply(await updateSendingMailbox(mailbox.id, payload, mailbox.version));
      ElMessage.success('已保存');
      return '';
    } catch (error) {
      await load();
      return outreachErrorMessage(error);
    } finally {
      mailboxBusy.value = '';
    }
  }

  async function changeMailbox(mailbox: SendingMailbox, payload: SendingMailboxInput) {
    const reason = await saveMailbox(mailbox, payload);
    if (reason) ElMessage.error(reason);
  }

  return {
    canView,
    canEdit,
    canEditMailbox,
    canAddMailbox,
    loading,
    saving,
    errorMessage,
    page,
    form,
    dirty,
    mailboxBusy,
    apply,
    load,
    save,
    saveMailbox,
    changeMailbox
  };
}

export type SendSettings = ReturnType<typeof useSendSettings>;
