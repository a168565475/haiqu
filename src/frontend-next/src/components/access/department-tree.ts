import type { AccessDepartment } from '@/types/access';

export type TreeDepartment = AccessDepartment & { depth: number };

/** 按上下级排好：上级在前，下级紧跟着，depth 是往里缩几格；公司那一层不列 */
export function departmentTree(departments: AccessDepartment[]): TreeDepartment[] {
  const company = departments.find(item => item.unit_code === 'HAIQU')?.id;
  const known = new Set(departments.map(item => item.id));
  const parentOf = (item: AccessDepartment) =>
    item.parent_id && item.parent_id !== company && known.has(item.parent_id) ? item.parent_id : null;
  const under = (parent: string | null, depth: number): TreeDepartment[] =>
    departments
      .filter(item => item.id !== company && parentOf(item) === parent)
      .flatMap(item => [{ ...item, depth }, ...under(item.id, depth + 1)]);
  return under(null, 0);
}

/** 这个部门和它下面所有的部门 */
export function withDescendants(departments: AccessDepartment[], id: string): Set<string> {
  const found = new Set([id]);
  for (const item of departmentTree(departments)) if (item.parent_id && found.has(item.parent_id)) found.add(item.id);
  return found;
}
