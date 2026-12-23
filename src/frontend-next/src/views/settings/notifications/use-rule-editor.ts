import { computed, reactive, ref, watch } from 'vue';
import { isAxiosError } from 'axios';
import * as api from '@/api/notifications';
import type { NotificationRule } from '@/types/notifications';
import { emptyRuleForm, ruleProblem, ruleToForm } from './rule-text';
import { usePreviewSend } from './use-preview-send';
import type { RuleList } from './use-rule-list';
import { useRulePreview } from './use-rule-preview';

/** 编辑窗口：改规则、生成预览、试发给一位员工 */
export function useRuleEditor(list: RuleList) {
  const dialogVisible = ref(false);
  const selected = ref<NotificationRule>();
  const etag = ref('');
  const saving = ref(false);
  const stale = ref(false);
  const operationError = ref('');
  const form = reactive(emptyRuleForm());
  let version = 0;

  const previewer = useRulePreview();
  const sender = usePreviewSend({ list, previewer, selected, saving, rejectAccess });
  const { previewing } = previewer;
  const { sending, awaitingOutcome, canSend } = sender;

  const busy = computed(() => saving.value || sending.value);
  const definitions = computed(() => selected.value?.variable_definitions || []);
  const isRequired = (name: string) => selected.value?.required_variables.includes(name) === true;
  const requiredDefinitions = computed(() => definitions.value.filter(item => isRequired(item.name)));
  const optionalDefinitions = computed(() => definitions.value.filter(item => !isRequired(item.name)));
  const availableRoles = computed(() => list.roles.value.filter(role => !role.archived));
  const edited = computed(
    () => Boolean(selected.value) && JSON.stringify(form) !== JSON.stringify(ruleToForm(selected.value!))
  );

  function clearEditor() {
    version += 1;
    previewer.clearPreview();
    sender.resetSender();
    dialogVisible.value = false;
    selected.value = undefined;
    etag.value = '';
    saving.value = false;
    stale.value = false;
    operationError.value = '';
    Object.assign(form, emptyRuleForm());
  }

  function rejectAccess(error: unknown) {
    const rejected = list.rejectAccess(error);
    if (rejected) clearEditor();
    return rejected;
  }

  function openEditor(rule: NotificationRule) {
    if (!list.canManage.value || list.loading.value || busy.value) return;
    clearEditor();
    selected.value = rule;
    etag.value = rule.etag;
    Object.assign(form, ruleToForm(rule));
    if (!etag.value) operationError.value = '通知规则版本缺失，请关闭弹窗并刷新后重试。';
    dialogVisible.value = true;
    if (canSend.value) sender.loadRecipients();
  }

  function applyDefaultCardBody() {
    if (!selected.value || busy.value || awaitingOutcome.value) return;
    form.body_template = selected.value.default_body_template;
    operationError.value = '';
  }

  /** 检查当前草稿；有问题时把原因显示在窗口里 */
  function validRule() {
    if (!list.canManage.value || !selected.value || busy.value) return undefined;
    const problem = ruleProblem(selected.value, form);
    if (problem) operationError.value = problem;
    return problem ? undefined : selected.value;
  }

  async function saveRule() {
    if (stale.value || !etag.value) return;
    const rule = validRule();
    if (!rule) return;
    const current = version;
    saving.value = true;
    operationError.value = '';
    list.notice.value = '';
    try {
      const payload = { ...form, name: form.name.trim(), recipient_role_codes: [...form.recipient_role_codes] };
      const result = await api.saveNotificationRule(rule.event_code, payload, etag.value);
      if (current !== version || !list.canManage.value) return;
      list.replaceRule({ ...result.data, etag: result.etag });
      clearEditor();
      list.notice.value = '通知规则已保存，新事件将使用新版本。';
    } catch (error) {
      if (current !== version || !list.canManage.value || rejectAccess(error)) return;
      stale.value = isAxiosError(error) && error.response?.status === 412;
      operationError.value = api.notificationError(error, '保存结果未确认，请关闭弹窗并刷新核实后再操作。');
    } finally {
      if (current === version) saving.value = false;
    }
  }

  async function previewRule() {
    if (previewing.value || awaitingOutcome.value) return;
    const rule = validRule();
    if (!rule) return;
    if (definitions.value.length !== rule.allowed_variables.length) {
      operationError.value = '变量说明未加载，请关闭弹窗并刷新页面。';
      return;
    }
    sender.clearSendState();
    operationError.value = '';
    const variables = Object.fromEntries(definitions.value.map(item => [item.name, item.example]));
    const draft = { ...form, recipient_role_codes: [...form.recipient_role_codes], variables };
    const failure = await previewer.generate(rule.event_code, draft, etag.value);
    if (!failure || !list.canManage.value || rejectAccess(failure.error)) return;
    operationError.value = api.notificationError(failure.error, '通知预览失败，请稍后重试。');
  }

  function closeDialog(done?: () => void) {
    if (busy.value) return;
    clearEditor();
    done?.();
  }

  watch(form, previewer.clearPreview, { flush: 'sync' });
  watch(
    sender.sendPermitted,
    allowed => {
      sender.resetSender();
      if (allowed && dialogVisible.value) sender.loadRecipients();
    },
    { flush: 'sync' }
  );

  return {
    ...previewer,
    ...sender,
    dialogVisible,
    selected,
    etag,
    form,
    saving,
    stale,
    busy,
    edited,
    operationError,
    availableRoles,
    requiredDefinitions,
    optionalDefinitions,
    clearEditor,
    openEditor,
    applyDefaultCardBody,
    saveRule,
    previewRule,
    closeDialog
  };
}

export type RuleEditor = ReturnType<typeof useRuleEditor>;
