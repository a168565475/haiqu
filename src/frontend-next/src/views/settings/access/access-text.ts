import type { AccessScope, CatalogEntry, Grant } from '@/types/access';

/** 需要再指定具体车间、工艺或材料分区的范围 */
export const resourceScopes: AccessScope[] = ['WORKSHOP', 'CRAFT', 'MATERIAL'];

export const resourceNames: Partial<Record<AccessScope, string>> = {
  WORKSHOP: '车间',
  CRAFT: '外协工艺',
  MATERIAL: '材料分区'
};

export const scopeNames: Record<AccessScope, string> = {
  OWN: '本人',
  TEAM: '所管团队',
  ALL: '全部',
  MODULE: '按模块',
  WORKSHOP: '指定车间',
  CRAFT: '指定工艺',
  MATERIAL: '指定材料分区',
  STOCK: '库存来源',
  FOLLOWED: '本人跟单任务'
};

export const operationColumns = [
  { key: 'view', label: '查看' },
  { key: 'add', label: '新增' },
  { key: 'change', label: '编辑' },
  { key: 'delete', label: '删除' },
  { key: 'submit', label: '提交' },
  { key: 'approve', label: '审批' }
];

export const dialogTitles = {
  resources: '选择操作范围',
  employeeName: '修改员工姓名',
  roleDepartment: '调整角色所属部门',
  newRole: '新建角色',
  copyRole: '复制为新角色',
  editRole: '修改角色资料',
  archiveRole: '确认角色状态变更',
  review: '确认角色权限变更',
  assign: '分配员工角色',
  account: '关联员工并创建账号',
  username: '设置员工登录名',
  password: '重置员工密码',
  status: '确认账号状态变更',
  effective: '员工有效权限',
  newTeam: '新建销售团队',
  editTeam: '修改团队名称',
  teamStatus: '确认团队状态变更',
  members: '添加未分组成员',
  special: '专项操作配置',
  audit: '授权变更详情'
};

export type DialogKind = keyof typeof dialogTitles;

export const auditNames: Record<string, string> = {
  EMPLOYEE_NAME_UPDATE: '修改员工姓名',
  DEPARTMENT_CREATE: '新建部门',
  DEPARTMENT_UPDATE: '修改部门',
  ROLE_DEPARTMENT_UPDATE: '调整角色部门',
  EMPLOYEE_DEPARTMENTS_REPLACE: '调整员工部门',
  ROLE_CREATE: '新建角色',
  ROLE_UPDATE: '修改角色',
  ROLE_GRANTS_REPLACE: '调整角色权限',
  ROLE_COPY: '复制角色',
  EMPLOYEE_ROLES_REPLACE: '分配员工角色',
  ACCOUNT_CREATE: '创建账号',
  ACCOUNT_STATUS: '账号启停',
  ACCOUNT_USERNAME: '设置登录名',
  ACCOUNT_PASSWORD_RESET: '重置密码',
  ACCOUNT_PASSWORD_CHANGE: '本人改密码',
  TEAM_CREATE: '新建团队',
  TEAM_UPDATE: '修改团队',
  TEAM_MEMBERS_ADD: '添加团队成员'
};

export const auditFieldLabels: Record<string, string> = {
  employee_name: '员工姓名',
  department_id: '所属部门',
  departments: '部门归属',
  unit_code: '部门编码',
  unit_name: '部门名称',
  sort_order: '排序',
  status: '状态',
  parent_id: '上级组织',
  role_code: '角色编号',
  code: '团队编号',
  display_name: '角色名称',
  description: '说明',
  archived: '已停用',
  name: '团队名称',
  username: '登录账号',
  is_active: '启用状态',
  password_reset: '密码已重置',
  password_changed: '密码已修改',
  manager_id: '客户经理',
  member_ids: '团队成员',
  role_ids: '分配角色',
  grants: '操作授权',
  copied_from_role_id: '复制来源'
};

export const normalizeGrants = (rows: Grant[]) =>
  JSON.stringify([...rows].sort((a, b) => (a.permission + a.scope).localeCompare(b.permission + b.scope)));

export const copyGrants = (rows: Grant[] = []): Grant[] =>
  rows.map(({ permission, scope, resource_ids: ids }) => ({
    permission,
    scope,
    ...(ids ? { resource_ids: [...ids] } : {})
  }));

/** 默认范围与单项勾选一致：能按模块就按模块，否则只给本人 */
export const defaultScope = (entry: CatalogEntry): AccessScope => (entry.scopes.includes('MODULE') ? 'MODULE' : 'OWN');

/** 一行或一个模块的勾选状态；未开放的权限不计入 */
export function selectionState(entries: CatalogEntry[], selectedCodes: Set<string>) {
  const available = entries.filter(entry => entry.available);
  const selected = available.filter(entry => selectedCodes.has(entry.code)).length;
  const checked = available.length > 0 && selected === available.length;
  const partial = selected > 0 && !checked;
  return { checked, partial, ariaChecked: partial ? ('mixed' as const) : checked, empty: !available.length };
}
