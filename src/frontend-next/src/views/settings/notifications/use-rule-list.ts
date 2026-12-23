import { computed, ref, watch } from 'vue';
import { isAxiosError } from 'axios';
import { groupNotificationRules } from '@/config/notificationMenuGroups';
import * as api from '@/api/notifications';
import type { NotificationRoleOption, NotificationRule } from '@/types/notifications';
import { useAuthStore } from '@/stores/auth';

/** 规则清单和页面权限；服务端拒绝后立即清空，不留旧内容 */
export function useRuleList() {
  const auth = useAuthStore();
  const permitted = computed(() => auth.managementCan('access_control.manage_notifications'));
  const forbidden = ref(false);
  const canManage = computed(() => permitted.value && !forbidden.value);
  const rules = ref<NotificationRule[]>([]);
  const roles = ref<NotificationRoleOption[]>([]);
  const loading = ref(false);
  const loadError = ref('');
  const notice = ref('');
  const activeGroup = ref('');
  const groupedRules = computed(() => groupNotificationRules(rules.value));
  const roleLabels = computed(() => new Map(roles.value.map(role => [role.role_code, role.display_name])));
  let version = 0;

  function clearList() {
    version += 1;
    rules.value = [];
    roles.value = [];
    activeGroup.value = '';
    loading.value = false;
    loadError.value = '';
    notice.value = '';
  }

  /** 登录失效或无权限：清空列表并返回 true，调用方据此清空自己的内容 */
  function rejectAccess(error: unknown) {
    if (!isAxiosError(error) || ![401, 403].includes(error.response?.status || 0)) return false;
    clearList();
    forbidden.value = true;
    loadError.value = api.notificationError(error, '当前账号无法访问通知规则。');
    return true;
  }

  async function loadRules() {
    if (!canManage.value || loading.value) return;
    const current = version;
    loading.value = true;
    loadError.value = '';
    notice.value = '';
    try {
      const result = await api.getNotificationRules();
      if (current !== version || !canManage.value) return;
      rules.value = result.data;
      roles.value = result.roles;
    } catch (error) {
      if (current !== version || !canManage.value || rejectAccess(error)) return;
      rules.value = [];
      roles.value = [];
      loadError.value = api.notificationError(error, '通知规则加载失败，请稍后重试。');
    } finally {
      if (current === version) loading.value = false;
    }
  }

  function replaceRule(rule: NotificationRule) {
    rules.value = rules.value.map(item => (item.event_code === rule.event_code ? rule : item));
  }

  function roleNames(rule: Pick<NotificationRule, 'recipient_scope' | 'recipient_role_codes'>) {
    if (rule.recipient_scope === 'INBOUND_OWNER') return '按回信负责人';
    return rule.recipient_role_codes.map(code => roleLabels.value.get(code) || code).join('、') || '未配置';
  }

  watch(
    groupedRules,
    groups => {
      if (!groups.some(group => group.key === activeGroup.value)) activeGroup.value = groups[0]?.key || '';
    },
    { immediate: true }
  );

  return {
    permitted,
    forbidden,
    canManage,
    rules,
    roles,
    loading,
    loadError,
    notice,
    activeGroup,
    groupedRules,
    clearList,
    rejectAccess,
    loadRules,
    replaceRule,
    roleNames
  };
}

export type RuleList = ReturnType<typeof useRuleList>;
