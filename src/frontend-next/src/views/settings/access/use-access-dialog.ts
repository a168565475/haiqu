import { computed, reactive, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import * as api from '@/api/access';
import { createClientUuid } from '@/utils/clientUuid';
import type { AccessAudit, AccessEmployee, AccessScope, EffectiveAccess, SalesTeam } from '@/types/access';
import { resourceNames, resourceScopes } from './access-text';
import type { DialogKind } from './access-text';
import type { AccessData } from './use-access-data';
import type { AccessText } from './use-access-text';
import type { RoleGrants } from './use-role-grants';

interface Sources {
  data: AccessData;
  text: AccessText;
  roleGrants: RoleGrants;
  team: Ref<SalesTeam | undefined>;
  teamId: Ref<string>;
  reload: () => Promise<void>;
}

const accountDialogs: DialogKind[] = ['account', 'username', 'password', 'status'];
const organizationDialogs: DialogKind[] = ['roleDepartment', 'employeeName'];
const readOnlyDialogs: DialogKind[] = ['effective', 'special', 'audit'];

const emptyForm = () => ({
  code: '',
  name: '',
  description: '',
  username: '',
  password: '',
  employeeId: '',
  managerId: '',
  departmentId: '',
  roleIds: [] as string[],
  memberIds: [] as string[]
});

const newCode = (prefix: string) => prefix + createClientUuid().replaceAll('-', '').toUpperCase();

/** 所有小窗口共用一套：同一时间只开一个，保存时先核对再提交 */
export function useAccessDialog({ data, text, roleGrants, team, teamId, reload }: Sources) {
  const { roles, employees, saving, stale, error, canManageAccess, canManageAccounts } = data;
  const { role, roleId, departmentId, grants } = roleGrants;
  const dialog = ref<DialogKind | ''>('');
  const dialogError = ref('');
  const subject = ref<AccessEmployee>();
  const effective = ref<EffectiveAccess>();
  const auditDetail = ref<AccessAudit>();
  const form = reactive(emptyForm());
  const readOnlyDialog = computed(() => dialog.value !== '' && readOnlyDialogs.includes(dialog.value));
  let effectiveRequest = 0;

  const assignableRoles = computed(() =>
    roles.value.filter(item => item.department_id && subject.value?.department_ids?.includes(item.department_id))
  );
  const retainedRoles = computed(() =>
    roles.value.filter(item => subject.value?.role_ids.includes(item.id) && !assignableRoles.value.includes(item))
  );
  const confirmDisabled = computed(
    () => saving.value || stale.value || (dialog.value === 'assign' && !subject.value?.department_ids?.length)
  );

  function canOpen(kind: DialogKind) {
    if (kind === 'account' && !data.canCreateAccount.value) return false;
    if (accountDialogs.includes(kind)) return canManageAccounts.value;
    if (organizationDialogs.includes(kind)) return data.canManageOrganization.value;
    return kind === 'effective' || kind === 'special' || canManageAccess.value;
  }

  /** 每个窗口打开时要先带出的内容 */
  function initialForm(kind: DialogKind, employee?: AccessEmployee) {
    const values = {
      ...emptyForm(),
      employeeId: employee?.id || '',
      roleIds: [...(employee?.role_ids || [])],
      departmentId: role.value?.department_id || ''
    };
    if (kind === 'editRole' && role.value) {
      values.name = role.value.display_name;
      values.description = role.value.description;
    }
    if (kind === 'employeeName' && employee) values.name = employee.display_name;
    if (kind === 'editTeam' && team.value) {
      values.name = team.value.name;
      values.managerId = team.value.manager_id;
    }
    if (kind === 'members' && team.value) values.memberIds = [...team.value.member_ids];
    if (kind === 'newRole' || kind === 'copyRole') values.code = newCode('ROLE_');
    if (kind === 'newTeam') values.code = newCode('TEAM_');
    return values;
  }

  function open(kind: DialogKind, employee?: AccessEmployee) {
    if (saving.value || !canOpen(kind)) return;
    dialogError.value = '';
    subject.value = employee;
    effectiveRequest += 1;
    Object.assign(form, initialForm(kind, employee));
    dialog.value = kind;
  }

  function close() {
    if (saving.value) return;
    effectiveRequest += 1;
    dialog.value = '';
    form.password = '';
    dialogError.value = '';
  }

  function beforeClose(done: () => void) {
    if (saving.value) return;
    form.password = '';
    dialogError.value = '';
    done();
  }

  async function showEffective(employee: AccessEmployee) {
    open('effective', employee);
    effective.value = undefined;
    const request = effectiveRequest;
    const current = () => request === effectiveRequest && dialog.value === 'effective';
    try {
      const result = await api.getEffectiveAccess(employee);
      if (current()) effective.value = result;
    } catch (cause) {
      if (current()) dialogError.value = api.accessError(cause);
    }
  }

  function showAudit(log: AccessAudit) {
    auditDetail.value = log;
    open('audit');
  }

  function showSpecial(groupKey: string) {
    roleGrants.specialResource.value = groupKey;
    open('special');
  }

  const scopeCode = ref('');
  const scopeSelection = ref<string[]>([]);
  const scopeReturnDialog = ref<DialogKind | ''>('');
  const selectedScopeGrant = computed(() =>
    grants.value.find(grant => grant.permission === scopeCode.value && resourceScopes.includes(grant.scope))
  );
  const scopeResourceName = computed(() => {
    const scope = selectedScopeGrant.value?.scope;
    return scope ? resourceNames[scope] || '' : '';
  });
  const resourceOptions = computed(() => {
    const scope = selectedScopeGrant.value?.scope;
    return (scope && text.resourceOptionsByScope.value[scope]) || [];
  });

  function configureScope(code: string) {
    scopeCode.value = code;
    scopeSelection.value = [...(selectedScopeGrant.value?.resource_ids || [])];
    scopeReturnDialog.value = dialog.value === 'special' ? 'special' : '';
    dialogError.value = '';
    dialog.value = 'resources';
  }

  function applyScope() {
    if (selectedScopeGrant.value) selectedScopeGrant.value.resource_ids = [...scopeSelection.value].sort();
    dialog.value = scopeReturnDialog.value;
  }

  /** 改成需要指定车间、工艺或分区的范围时，马上请人选具体的 */
  function updateGrant(code: string, scopes: AccessScope[]) {
    if (!canManageAccess.value) return;
    const previous = grants.value.filter(grant => grant.permission === code);
    const resourceIds = (scope: AccessScope) => previous.find(grant => grant.scope === scope)?.resource_ids || [];
    grants.value = [
      ...grants.value.filter(grant => grant.permission !== code),
      ...scopes.map(scope => ({
        permission: code,
        scope,
        ...(resourceScopes.includes(scope) ? { resource_ids: [...resourceIds(scope)] } : {})
      }))
    ];
    if (scopes.some(scope => resourceScopes.includes(scope))) configureScope(code);
  }

  function showNewRole(id: string) {
    roleId.value = id;
    departmentId.value = 'unclassified';
  }

  const roleData = () => ({
    role_code: form.code.trim(),
    display_name: form.name.trim(),
    description: form.description.trim()
  });

  const submitters: Partial<Record<DialogKind, () => Promise<unknown>>> = {
    newRole: async () => showNewRole((await api.createRole(roleData())).id),
    copyRole: async () => role.value && showNewRole((await api.copyRole(role.value, roleData())).id),
    roleDepartment: async () => {
      if (!role.value) return;
      await api.setRoleDepartment(role.value, form.departmentId || null);
      departmentId.value = form.departmentId || 'unclassified';
    },
    editRole: async () => {
      const { display_name: name, description } = roleData();
      if (role.value) await api.updateRole(role.value, { display_name: name, description });
    },
    archiveRole: async () => role.value && api.updateRole(role.value, { archived: !role.value.archived }),
    review: async () => role.value && api.saveGrants(role.value, grants.value),
    employeeName: async () => subject.value && api.renameEmployee(subject.value, form.name.trim()),
    assign: async () => subject.value && api.assignRoles(subject.value, form.roleIds),
    account: async () => {
      const employee = employees.value.find(item => item.id === form.employeeId);
      if (!employee) throw new Error('employee');
      await api.createAccount(employee, { username: form.username.trim(), password: form.password });
    },
    username: async () => subject.value && api.setUsername(subject.value, form.username.trim()),
    password: async () => subject.value && api.resetPassword(subject.value, form.password),
    status: async () => subject.value && api.setAccountStatus(subject.value, !subject.value.account_active),
    newTeam: async () => {
      const added = await api.createTeam({
        code: form.code.trim(),
        name: form.name.trim(),
        manager_id: form.managerId
      });
      teamId.value = added.id;
    },
    editTeam: async () =>
      team.value && api.updateTeam(team.value, { name: form.name.trim(), manager_id: form.managerId }),
    teamStatus: async () => team.value && api.updateTeam(team.value, { is_active: !team.value.is_active }),
    members: async () => team.value && api.setTeamMembers(team.value, form.memberIds)
  };

  async function submit() {
    const kind = dialog.value;
    if (saving.value || !kind) return;
    if (kind === 'assign' && !subject.value?.department_ids?.length) return;
    if (kind === 'employeeName' && !form.name.trim()) {
      dialogError.value = '请输入员工姓名。';
      return;
    }
    if (kind === 'username' && !form.username.trim()) {
      dialogError.value = '请输入登录名。';
      return;
    }
    saving.value = true;
    dialogError.value = '';
    let succeeded = false;
    try {
      await submitters[kind]?.();
      succeeded = true;
      dialog.value = '';
      form.password = '';
      ElMessage.success('已保存');
      await reload();
    } catch (cause) {
      if (isAxiosError(cause) && cause.response?.status === 412) stale.value = true;
      if (succeeded) error.value = '保存已成功，但列表刷新失败。请重新加载查看最新结果。';
      else dialogError.value = api.accessError(cause);
    } finally {
      saving.value = false;
    }
  }

  /** 离开页面或失去权限时，作废还没回来的查询并清掉已填的密码 */
  function discard() {
    effectiveRequest += 1;
    dialog.value = '';
    form.password = '';
  }

  return {
    dialog,
    dialogError,
    subject,
    effective,
    auditDetail,
    form,
    readOnlyDialog,
    confirmDisabled,
    assignableRoles,
    retainedRoles,
    open,
    close,
    beforeClose,
    showEffective,
    showAudit,
    showSpecial,
    scopeCode,
    scopeSelection,
    scopeResourceName,
    resourceOptions,
    configureScope,
    applyScope,
    updateGrant,
    submit,
    discard
  };
}

export type AccessDialog = ReturnType<typeof useAccessDialog>;
