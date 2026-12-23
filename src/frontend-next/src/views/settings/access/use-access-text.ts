import { computed } from 'vue';
import type { AccessAudit, AccessScope, EffectiveAccess, Grant, ScopeOption } from '@/types/access';
import { auditFieldLabels, resourceScopes, scopeNames } from './access-text';
import type { AccessData } from './use-access-data';

type EffectiveEntry = EffectiveAccess['actions'][string];

/** 把授权内容写成人能看懂的话：确认保存、有效权限、授权记录共用 */
export function useAccessText(data: AccessData) {
  const { roles, employees, scopeOptions, catalogByCode, departmentName } = data;

  const resourceOptionsByScope = computed<Partial<Record<AccessScope, ScopeOption[]>>>(() => ({
    WORKSHOP: scopeOptions.value.workshops,
    CRAFT: scopeOptions.value.crafts,
    MATERIAL: scopeOptions.value.material_sections ?? []
  }));

  function scopeLabel(scope: AccessScope, ids: string[] = []) {
    if (!resourceScopes.includes(scope)) return scopeNames[scope];
    const options = resourceOptionsByScope.value[scope] ?? [];
    const names = ids.map(id => options.find(option => option.id === id)?.name || '历史资源');
    return `${scopeNames[scope]}：${names.join('、') || '未选择（无可访问资源）'}`;
  }

  function describe(rows: Grant[]) {
    if (!rows.length) return '不允许';
    return [...new Set(rows.map(grant => scopeLabel(grant.scope, grant.resource_ids)))].join(' + ');
  }

  function effectiveDescription(entry: EffectiveEntry) {
    const idsOf = (scope: AccessScope) =>
      entry.sources.filter(source => source.scope === scope).flatMap(source => source.resource_ids || []);
    return entry.scopes.map(scope => scopeLabel(scope, [...new Set(idsOf(scope))])).join(' + ');
  }

  function sourceDescription(code: string, source: EffectiveEntry['sources'][number]) {
    const name = roles.value.find(role => role.id === source.role_id)?.display_name || '超级管理员';
    if (!source.scope) return name;
    return `${name} · ${describe([{ permission: code, scope: source.scope, resource_ids: source.resource_ids }])}`;
  }

  const permissionLabel = (code: string) => catalogByCode.value[code]?.label || code;
  const roleLabel = (id: unknown) => roles.value.find(role => role.id === id)?.display_name;
  const employeeLabel = (id: unknown) => employees.value.find(employee => employee.id === id)?.display_name;

  function departmentHistory(item: Record<string, unknown>) {
    const name = item.department_name || departmentName(String(item.department_id));
    const period = `${item.effective_from || ''} 至 ${item.effective_to || '长期有效'}`;
    return `${name}${item.is_primary ? '（主部门）' : ''} ${item.position_title || ''} ${period}`;
  }

  const listText: Record<string, (rows: unknown[]) => string> = {
    grants: rows =>
      (rows as Grant[]).map(grant => `${permissionLabel(grant.permission)}：${describe([grant])}`).join('\n') ||
      '无授权',
    role_ids: rows => rows.map(id => roleLabel(id) || '历史对象').join('、') || '无',
    member_ids: rows => rows.map(id => employeeLabel(id) || '历史对象').join('、') || '无',
    departments: rows => rows.map(item => departmentHistory(item as Record<string, unknown>)).join('\n') || '无'
  };
  const departmentText = (value: unknown) => departmentName(typeof value === 'string' ? value : null);
  const singleText: Record<string, (value: unknown) => string> = {
    department_id: departmentText,
    parent_id: departmentText,
    manager_id: value => employeeLabel(value) || '历史员工',
    copied_from_role_id: value => roleLabel(value) || '历史角色'
  };

  function auditValue(key: string, value: unknown) {
    if (listText[key] && Array.isArray(value)) return listText[key](value);
    if (singleText[key]) return singleText[key](value);
    if (typeof value === 'boolean') return value ? '是' : '否';
    return String(value || '—');
  }

  function auditRows(content: Record<string, unknown>) {
    return Object.entries(content)
      .filter(([key]) => key !== 'id')
      .map(([key, value]) => ({ label: auditFieldLabels[key] || key, value: auditValue(key, value) }));
  }

  function auditTarget({ after_data: after, object_id: id }: AccessAudit) {
    const recorded = after.employee_name || after.display_name || after.name || after.username;
    return String(recorded || employeeLabel(id) || roleLabel(id) || '授权对象');
  }

  return {
    resourceOptionsByScope,
    describe,
    effectiveDescription,
    sourceDescription,
    permissionLabel,
    auditRows,
    auditTarget
  };
}

export type AccessText = ReturnType<typeof useAccessText>;
