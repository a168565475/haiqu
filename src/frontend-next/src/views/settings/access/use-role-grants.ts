import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { accessMenuOptions, groupAccessCatalog, permissionMenu } from '@/utils/accessMenuGroups';
import { withDescendants } from '@/components/access/department-tree';
import type { CatalogEntry, Grant } from '@/types/access';
import { copyGrants, defaultScope, normalizeGrants, selectionState } from './access-text';
import type { AccessData } from './use-access-data';
import type { AccessText } from './use-access-text';

/** 部门 → 角色 → 权限表。勾选只改草稿，确认保存时才提交 */
export function useRoleGrants(data: AccessData, text: AccessText) {
  const { roles, catalog, departmentList, canManageAccess, loading, saving, stale } = data;
  const departmentId = ref('all');
  const roleId = ref('');
  const grants = ref<Grant[]>([]);
  const roleQuery = ref('');
  const roleFilter = ref('');
  const moduleQuery = ref('');
  const moduleFilter = ref('');
  const moduleGroup = ref('all');
  const specialResource = ref('');

  const role = computed(() => roles.value.find(item => item.id === roleId.value));
  const dirty = computed(
    () => Boolean(role.value) && normalizeGrants(grants.value) !== normalizeGrants(role.value?.grants ?? [])
  );
  /** 点上级部门，下级部门的角色也列出来 */
  const chosenDepartments = computed(() => withDescendants(departmentList.value, departmentId.value));
  const visibleRoles = computed(() =>
    roles.value.filter(item => {
      const inDepartment =
        departmentId.value === 'all' || chosenDepartments.value.has(item.department_id || 'unclassified');
      return inDepartment && item.display_name.includes(roleFilter.value);
    })
  );

  const groups = computed(() => groupAccessCatalog(catalog.value));
  const visibleGroups = computed(() =>
    groups.value.filter(
      group =>
        (moduleGroup.value === 'all' || group.module === moduleGroup.value) &&
        (group.name + group.moduleName).includes(moduleFilter.value)
    )
  );
  const moduleOptions = computed(() => [
    { value: 'all', label: '全部模块' },
    ...accessMenuOptions.map(menu => ({ value: menu.key, label: menu.label })),
    ...(groups.value.some(group => group.module === 'unmapped') ? [{ value: 'unmapped', label: '其他权限' }] : [])
  ]);
  const moduleEntries = computed(() => catalog.value.filter(entry => permissionMenu(entry) === moduleGroup.value));
  const emptyPermissionMessage = computed(() =>
    ['workbench', 'boards'].includes(moduleGroup.value) && !moduleEntries.value.length
      ? '此菜单没有独立权限项，沿用对应业务页面的权限，请在生产、车间、仓库等分组中配置。'
      : '没有匹配的业务模块'
  );
  const specialEntries = computed(
    () =>
      groups.value
        .find(group => group.key === specialResource.value)
        ?.entries.filter(entry => entry.action === 'special') || []
  );

  const grantsDisabled = computed(
    () => !role.value || role.value.archived || loading.value || saving.value || stale.value || !canManageAccess.value
  );
  const selectedCodes = computed(() => new Set(grants.value.map(grant => grant.permission)));
  const stateOf = (entries: CatalogEntry[]) => selectionState(entries, selectedCodes.value);
  const moduleState = computed(() => stateOf(moduleEntries.value));

  function selectGrants(entries: CatalogEntry[], checked: boolean) {
    if (grantsDisabled.value) return;
    const available = entries.filter(entry => entry.available);
    if (!checked) {
      const codes = new Set(available.map(entry => entry.code));
      grants.value = grants.value.filter(grant => !codes.has(grant.permission));
      return;
    }
    // 只补没勾的，已有的数据范围和指定车间、工艺保持原样
    const added = available.filter(entry => !selectedCodes.value.has(entry.code));
    grants.value = [...grants.value, ...added.map(entry => ({ permission: entry.code, scope: defaultScope(entry) }))];
  }

  const changes = computed(() => {
    const before = role.value?.grants || [];
    const codes = [...new Set([...before, ...grants.value].map(grant => grant.permission))];
    return codes
      .map(code => ({
        code,
        old: before.filter(grant => grant.permission === code),
        next: grants.value.filter(grant => grant.permission === code)
      }))
      .filter(({ old, next }) => normalizeGrants(old) !== normalizeGrants(next))
      .map(({ code, old, next }) => ({
        label: text.permissionLabel(code),
        before: text.describe(old),
        after: text.describe(next)
      }));
  });

  function resetDraft() {
    grants.value = copyGrants(role.value?.grants);
  }

  function showRole(id: string) {
    roleId.value = id;
    resetDraft();
    stale.value = false;
  }

  /** 当前角色不在筛选结果里时，换成结果里的第一个 */
  function showVisibleRole() {
    const kept = visibleRoles.value.some(item => item.id === roleId.value);
    showRole(kept ? roleId.value : visibleRoles.value[0]?.id || '');
  }

  function allowSwitch() {
    if (!dirty.value) return true;
    ElMessage.warning('请先保存或撤销当前角色修改。');
    return false;
  }

  function chooseRole(id: string) {
    if (allowSwitch()) showRole(id);
  }

  function chooseDepartment(id: string) {
    if (!allowSwitch()) return;
    departmentId.value = id;
    showVisibleRole();
  }

  return {
    departmentId,
    roleId,
    role,
    grants,
    dirty,
    changes,
    roleQuery,
    roleFilter,
    visibleRoles,
    moduleQuery,
    moduleFilter,
    moduleGroup,
    moduleOptions,
    moduleEntries,
    moduleState,
    visibleGroups,
    emptyPermissionMessage,
    specialResource,
    specialEntries,
    grantsDisabled,
    stateOf,
    selectGrants,
    resetDraft,
    showVisibleRole,
    allowSwitch,
    chooseRole,
    chooseDepartment
  };
}

export type RoleGrants = ReturnType<typeof useRoleGrants>;
